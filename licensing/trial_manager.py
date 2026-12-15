from contextlib import closing
from datetime import datetime, timedelta, timezone
from math import ceil
from pathlib import Path

from app_paths import DB_PATH, PROFILE_DB_PATH
from licensing.profile_database import get_profile_connection
from licensing.profile_manager import (
    _read_profile,
    _parse_utc,
    ProfileDataError,
    TRIAL_DAYS,
)
from licensing.ownership import (
    _connect_inventory,
    _read_owner,
    OwnershipError,
)
from licensing.security import protect_data
TRIAL_ACTIVE = "TRIAL_ACTIVE"
TRIAL_EXPIRED = "TRIAL_EXPIRED"
CLOCK_ROLLBACK = "CLOCK_ROLLBACK"

def synchronize_trial_start(
    db_path=DB_PATH,
    profile_db_path=PROFILE_DB_PATH
):
    if not Path(profile_db_path).is_file():
        raise FileNotFoundError(
            "БД профиля не найдена"
        )

    if Path(db_path).resolve() == Path(profile_db_path).resolve():
        raise ValueError(
            "Товарная БД и БД профиля совпадают"
        )

    with closing(get_profile_connection(profile_db_path)) as profile_db:
        with closing(_connect_inventory(db_path, "rw")) as inventory_db:
            with profile_db, inventory_db:
                profile_db.execute("BEGIN IMMEDIATE")
                inventory_db.execute("BEGIN IMMEDIATE")

                state = _read_profile(profile_db)
                owner = _read_owner(inventory_db)

                if state is None or owner is None:
                    raise OwnershipError(
                        "Профиль или привязка БД отсутствует"
                    )

                profile = state["profile"]
                trial = state["trial"]

                if (
                    owner["email"] != profile["email"]
                    or owner["account_id"] != profile["account_id"]
                ):
                    raise OwnershipError(
                        "БД принадлежит другому аккаунту"
                    )

                profile_start = datetime.fromisoformat(
                    trial["started_at"]
                )

                inventory_start = datetime.fromisoformat(
                    owner["trial_started_at"]
                )

                earliest = min(
                    profile_start,
                    inventory_start
                )

                if profile_start > earliest:
                    trial["started_at"] = earliest.isoformat()

                    trial["expires_at"] = (
                        earliest + timedelta(days=TRIAL_DAYS)
                    ).isoformat()

                    profile_db.execute("""
                        UPDATE trial
                        SET protected_data = ?
                        WHERE profile_id = 1
                    """, (
                        protect_data(trial, "trial"),
                    ))

                if inventory_start > earliest:
                    owner["trial_started_at"] = earliest.isoformat()

                    inventory_db.execute("""
                        UPDATE database_owner
                        SET protected_data = ?
                        WHERE id = 1
                    """, (
                        protect_data(owner, "database_owner"),
                    ))

                return earliest.isoformat()
def check_trial_status(
    profile_db_path=PROFILE_DB_PATH,
    *,
    now=None
):
    """
    Проверяет состояние пробного периода,
    контролирует системное время и обновляет
    последнее известное время работы.
    """

    if not Path(profile_db_path).is_file():
        raise FileNotFoundError(
            "БД профиля не найдена"
        )

    with closing(
        get_profile_connection(profile_db_path)
    ) as db:
        with db:
            db.execute("BEGIN IMMEDIATE")

            state = _read_profile(db)

            if state is None:
                raise ProfileDataError(
                    "Профиль не создан"
                )

            trial = state["trial"]

            current_time = (
                datetime.now(timezone.utc)
                if now is None
                else now
            )

            if (
                not isinstance(current_time, datetime)
                or current_time.utcoffset() is None
            ):
                raise ValueError(
                    "Время должно содержать часовой пояс"
                )

            current_time = current_time.astimezone(
                timezone.utc
            )

            started = _parse_utc(
                trial["started_at"]
            )

            expires = _parse_utc(
                trial["expires_at"]
            )

            last_seen = _parse_utc(
                trial["last_seen_at"]
            )

            # Проверяем перевод системного времени назад
            if current_time < last_seen:
                status = CLOCK_ROLLBACK

            else:
                # Сохраняем только более позднее время
                if current_time > last_seen:

                    trial["last_seen_at"] = (
                        current_time.isoformat()
                    )

                    db.execute("""
                        UPDATE trial
                        SET protected_data = ?
                        WHERE profile_id = 1
                    """, (
                        protect_data(trial, "trial"),
                    ))

                    last_seen = current_time

                if current_time >= expires:
                    status = TRIAL_EXPIRED

                else:
                    status = TRIAL_ACTIVE

            # Перевод часов назад не увеличивает
            # отображаемое оставшееся время
            effective_time = max(
                current_time,
                last_seen
            )

            remaining_seconds = max(
                0,
                (expires - effective_time).total_seconds()
            )

            remaining_days = ceil(
                remaining_seconds / 86400
            )

            return {
                "status": status,
                "started_at": started.isoformat(),
                "expires_at": expires.isoformat(),
                "last_seen_at": last_seen.isoformat(),
                "checked_at": current_time.isoformat(),
                "remaining_days": remaining_days,
            }