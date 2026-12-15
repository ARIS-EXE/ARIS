from contextlib import closing, contextmanager
from datetime import timedelta

from app_paths import DB_PATH, PROFILE_DB_PATH

from backup.restore_validation import (
    prepare_restore_archive,
    RestoreValidationError,
    _check_database,
    _same_account,
)

from backup.profile_merge import merge_profile_for_restore

from licensing.profile_database import get_profile_connection

from licensing.profile_manager import (
    _read_profile,
    _parse_utc,
    TRIAL_DAYS,
)

from licensing.ownership import read_database_owner

from licensing.migration import (
    migrate_inventory_database,
    INVENTORY_SCHEMA_VERSION,
)

from licensing.security import protect_data
from licensing.trial_manager import synchronize_trial_start


def _preserve_current_owner_date(profile_path, owner):
    with closing(get_profile_connection(profile_path)) as db:
        with db:
            db.execute("BEGIN IMMEDIATE")

            state = _read_profile(db)

            if state is None or not _same_account(
                owner, state["profile"]
            ):
                raise RestoreValidationError(
                    "Текущая товарная БД принадлежит другому аккаунту"
                )

            trial = state["trial"]

            started = _parse_utc(
                trial["started_at"]
            )

            owner_start = _parse_utc(
                owner["trial_started_at"]
            )

            if owner_start < started:
                trial["started_at"] = owner_start.isoformat()

                trial["expires_at"] = (
                    owner_start + timedelta(days=TRIAL_DAYS)
                ).isoformat()

                db.execute("""
                    UPDATE trial
                    SET protected_data = ?
                    WHERE profile_id = 1
                """, (
                    protect_data(trial, "trial"),
                ))


@contextmanager
def prepare_restore_files(
    backup_path,
    current_inventory_path=DB_PATH,
    current_profile_path=PROFILE_DB_PATH
):
    if _check_database(
        current_inventory_path
    ) != INVENTORY_SCHEMA_VERSION:
        raise RestoreValidationError(
            "Некорректная версия текущей товарной БД"
        )

    current_owner = read_database_owner(
        current_inventory_path
    )

    if current_owner is None:
        raise RestoreValidationError(
            "Текущая товарная БД не привязана к аккаунту"
        )

    with prepare_restore_archive(
        backup_path,
        current_profile_path
    ) as prepared:

        inventory_path = prepared["inventory_path"]

        merged_path = (
            inventory_path.parent / "merged_profile.db"
        )

        merge_profile_for_restore(
            current_profile_path,
            prepared["profile_path"],
            merged_path
        )

        _preserve_current_owner_date(
            merged_path,
            current_owner
        )

        migration = migrate_inventory_database(
            inventory_path,
            merged_path
        )

        synchronize_trial_start(
            inventory_path,
            merged_path
        )

        _check_database(inventory_path)
        _check_database(merged_path)

        yield {
            "format_version": prepared["format_version"],
            "inventory_path": inventory_path,
            "profile_path": merged_path,
            "images_path": prepared["images_path"],
            "corrected_sales": migration["corrected_sales"],
        }