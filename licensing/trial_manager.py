from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

from app_paths import DB_PATH, PROFILE_DB_PATH
from licensing.profile_database import get_profile_connection
from licensing.profile_manager import _read_profile, TRIAL_DAYS
from licensing.ownership import (
    _connect_inventory,
    _read_owner,
    OwnershipError,
)
from licensing.security import protect_data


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