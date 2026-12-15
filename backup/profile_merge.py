import sqlite3
from contextlib import closing
from datetime import timedelta
from pathlib import Path

from licensing.profile_database import PROFILE_SCHEMA_VERSION
from licensing.profile_manager import (
    _read_profile,
    _parse_utc,
    TRIAL_DAYS,
)
from licensing.security import protect_data


class ProfileMergeError(ValueError):
    pass


def _open_readonly(path):
    path = Path(path).resolve()

    return sqlite3.connect(
        path.as_uri() + "?mode=ro",
        uri=True
    )


def _checked_state(db):
    if db.execute(
        "PRAGMA user_version"
    ).fetchone()[0] != PROFILE_SCHEMA_VERSION:
        raise ProfileMergeError(
            "Неподдерживаемая версия БД профиля"
        )

    if db.execute(
        "PRAGMA integrity_check"
    ).fetchall() != [("ok",)]:
        raise ProfileMergeError(
            "Повреждена БД профиля"
        )

    if db.execute(
        "PRAGMA foreign_key_check"
    ).fetchone() is not None:
        raise ProfileMergeError(
            "Нарушены внешние ключи БД профиля"
        )

    state = _read_profile(db)

    if state is None:
        raise ProfileMergeError(
            "Профиль отсутствует"
        )

    # Временно, до реализации проверки лицензий и запросов
    for table in ("licenses", "activation_requests"):
        if db.execute(
            f"SELECT 1 FROM {table} LIMIT 1"
        ).fetchone():
            raise ProfileMergeError(
                "Объединение лицензий и запросов "
                "пока не реализовано"
            )

    return state


def merge_profile_for_restore(
    current_profile_path,
    archived_profile_path,
    output_path
):
    output = Path(output_path).resolve()

    # Запрещаем перезапись существующего файла
    with output.open("xb"):
        pass

    try:
        with closing(_open_readonly(current_profile_path)) as source:
            with closing(sqlite3.connect(output)) as target:

                source.backup(target)

                target.execute(
                    "PRAGMA foreign_keys = ON"
                )

                with target:
                    target.execute("BEGIN IMMEDIATE")

                    current = _checked_state(target)

                    if archived_profile_path is not None:

                        with closing(_open_readonly(archived_profile_path)) as archive:
                            archive.execute("BEGIN")
                            saved = _checked_state(archive)

                        profile = current["profile"]
                        trial = current["trial"]

                        saved_profile = saved["profile"]
                        saved_trial = saved["trial"]

                        if any(
                            profile[key] != saved_profile[key]
                            for key in ("email", "account_id")
                        ):
                            raise ProfileMergeError(
                                "Резервная копия принадлежит "
                                "другому аккаунту"
                            )

                        profile["registered_at"] = min(
                            _parse_utc(profile["registered_at"]),
                            _parse_utc(saved_profile["registered_at"])
                        ).isoformat()

                        started = min(
                            _parse_utc(trial["started_at"]),
                            _parse_utc(saved_trial["started_at"])
                        )

                        trial["started_at"] = started.isoformat()

                        trial["expires_at"] = (
                            started + timedelta(days=TRIAL_DAYS)
                        ).isoformat()

                        trial["last_seen_at"] = max(
                            _parse_utc(trial["last_seen_at"]),
                            _parse_utc(saved_trial["last_seen_at"])
                        ).isoformat()

                        target.execute("""
                            UPDATE profile
                            SET protected_data = ?
                            WHERE id = 1
                        """, (
                            protect_data(profile, "profile"),
                        ))

                        target.execute("""
                            UPDATE trial
                            SET protected_data = ?
                            WHERE profile_id = 1
                        """, (
                            protect_data(trial, "trial"),
                        ))

                    result = _checked_state(target)

        return result

    except BaseException:
        output.unlink(missing_ok=True)
        raise