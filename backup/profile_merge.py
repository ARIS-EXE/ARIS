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
from licensing.request_manager import _read_requests
from licensing import activation_manager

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

    return state

def _checked_history(db, state, public_key):
    account = state["profile"]

    try:
        requests = _read_requests(db, account)

        licenses = activation_manager._read_licenses(
            db, account, requests, public_key
        )

    except (
        ValueError,
        TypeError,
        KeyError,
        OverflowError
    ) as exc:
        raise ProfileMergeError(
            f"Некорректная история лицензирования: {exc}"
        ) from exc

    return (
        {
            item["request_id"]: item
            for item in requests
        },
        {
            item["license_id"]: item
            for item in licenses
        },
    )


def _merge_history(
    target,
    archive,
    current_history,
    saved_history
):
    current_requests, current_licenses = current_history
    saved_requests, saved_licenses = saved_history

    used_requests = {
        item["request_id"]: license_id
        for license_id, item in current_licenses.items()
    }

    # Объединяем запросы
    for request_id, item in saved_requests.items():

        if request_id in current_requests:
            if current_requests[request_id] != item:
                raise ProfileMergeError(
                    f"Конфликт данных запроса: {request_id}"
                )

            continue

        protected = archive.execute("""
            SELECT protected_data
            FROM activation_requests
            WHERE request_id = ?
        """, (request_id,)).fetchone()[0]

        target.execute("""
            INSERT INTO activation_requests (
                request_id,
                profile_id,
                protected_data
            )
            VALUES (?, 1, ?)
        """, (
            request_id,
            protected
        ))

    # Объединяем лицензии
    for license_id, item in saved_licenses.items():

        if license_id in current_licenses:
            if current_licenses[license_id] != item:
                raise ProfileMergeError(
                    f"Конфликт данных лицензии: {license_id}"
                )

            continue

        request_id = item["request_id"]

        if request_id in used_requests:
            raise ProfileMergeError(
                f"Разные лицензии для одного запроса: {request_id}"
            )

        target.execute("""
            INSERT INTO licenses (
                license_id,
                profile_id,
                signed_token
            )
            VALUES (?, 1, ?)
        """, (
            license_id,
            item["token"]
        ))

        used_requests[request_id] = license_id

def merge_profile_for_restore(
    current_profile_path,
    archived_profile_path,
    output_path,
    *,
    public_key=None
):
    output = Path(output_path).resolve()

    # Запрещаем перезапись существующего файла
    with output.open("xb"):
        pass

    try:
        key = (
            activation_manager.load_public_key()
            if public_key is None
            else public_key
        )

        with closing(
            _open_readonly(current_profile_path)
        ) as source:

            with closing(
                sqlite3.connect(output)
            ) as target:

                source.backup(target)

                target.execute(
                    "PRAGMA foreign_keys = ON"
                )

                with target:
                    target.execute("BEGIN IMMEDIATE")

                    current = _checked_state(target)

                    current_history = _checked_history(
                        target, current, key
                    )

                    if archived_profile_path is not None:

                        with closing(
                            _open_readonly(
                                archived_profile_path
                            )
                        ) as archive:

                            archive.execute("BEGIN")

                            saved = _checked_state(archive)

                            if any(
                                current["profile"][field]
                                != saved["profile"][field]
                                for field in (
                                    "email",
                                    "account_id"
                                )
                            ):
                                raise ProfileMergeError(
                                    "Резервная копия принадлежит "
                                    "другому аккаунту"
                                )

                            saved_history = _checked_history(
                                archive, saved, key
                            )

                            _merge_history(
                                target,
                                archive,
                                current_history,
                                saved_history
                            )

                        profile = current["profile"]
                        trial = current["trial"]

                        saved_profile = saved["profile"]
                        saved_trial = saved["trial"]

                        profile["registered_at"] = min(
                            _parse_utc(
                                profile["registered_at"]
                            ),
                            _parse_utc(
                                saved_profile["registered_at"]
                            )
                        ).isoformat()

                        started = min(
                            _parse_utc(
                                trial["started_at"]
                            ),
                            _parse_utc(
                                saved_trial["started_at"]
                            )
                        )

                        trial["started_at"] = (
                            started.isoformat()
                        )

                        trial["expires_at"] = (
                            started
                            + timedelta(days=TRIAL_DAYS)
                        ).isoformat()

                        trial["last_seen_at"] = max(
                            _parse_utc(
                                trial["last_seen_at"]
                            ),
                            _parse_utc(
                                saved_trial["last_seen_at"]
                            )
                        ).isoformat()

                        target.execute("""
                            UPDATE profile
                            SET protected_data = ?
                            WHERE id = 1
                        """, (
                            protect_data(
                                profile, "profile"
                            ),
                        ))

                        target.execute("""
                            UPDATE trial
                            SET protected_data = ?
                            WHERE profile_id = 1
                        """, (
                            protect_data(
                                trial, "trial"
                            ),
                        ))

                    result = _checked_state(target)

                    # Итоговая проверка объединённой истории
                    _checked_history(
                        target, result, key
                    )

        return result

    except BaseException:
        output.unlink(missing_ok=True)
        raise