import sqlite3
import uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from app_paths import DB_PATH, PROFILE_DB_PATH
from licensing.profile_manager import load_profile
from licensing.ownership import (
    OwnershipError,
    _connect_inventory,
    _read_owner,
    _bind_owner,
)


INVENTORY_SCHEMA_VERSION = 1


class MigrationError(ValueError):
    pass


SALE_TOTALS_SQL = """
    SELECT
        s.id,
        COALESCE(SUM(si.sale_price), 0)
    FROM sales s
    LEFT JOIN sale_items si ON si.sale_id = s.id
    GROUP BY s.id
    HAVING s.total_buyer_paid IS NOT
        COALESCE(SUM(si.sale_price), 0)
"""


def _check_integrity(db):
    if db.execute(
        "PRAGMA integrity_check"
    ).fetchall() != [("ok",)]:
        raise MigrationError(
            "Ошибка целостности товарной БД"
        )

    if db.execute(
        "PRAGMA foreign_key_check"
    ).fetchone() is not None:
        raise MigrationError(
            "Нарушены внешние ключи товарной БД"
        )


def _create_migration_backup(db_path):
    path = Path(db_path).resolve()

    folder = path.parent / "migration_backups"
    folder.mkdir(parents=True, exist_ok=True)

    stamp = datetime.now(
        timezone.utc
    ).strftime("%Y%m%d_%H%M%S")

    backup_path = folder / (
        f"inventory_{stamp}_{uuid.uuid4().hex}.db"
    )

    try:
        with closing(
            _connect_inventory(path, "ro")
        ) as source:
            with closing(
                sqlite3.connect(backup_path)
            ) as target:
                source.backup(target)
                _check_integrity(target)

    except Exception:
        backup_path.unlink(missing_ok=True)
        raise

    return backup_path


def migrate_inventory_database(
    db_path=DB_PATH,
    profile_db_path=PROFILE_DB_PATH
):
    state = load_profile(profile_db_path)

    if state is None:
        raise MigrationError(
            "Профиль ещё не создан"
        )

    with closing(
        _connect_inventory(db_path, "rw")
    ) as db:
        db.execute("PRAGMA foreign_keys = ON")

        with db:
            db.execute("BEGIN IMMEDIATE")

            version = db.execute(
                "PRAGMA user_version"
            ).fetchone()[0]

            if version not in (
                0, INVENTORY_SCHEMA_VERSION
            ):
                raise MigrationError(
                    "Неподдерживаемая версия "
                    f"товарной БД: {version}"
                )

            owner = _read_owner(db)
            profile = state["profile"]

            if owner is not None and (
                owner["email"] != profile["email"]
                or owner["account_id"] != profile["account_id"]
            ):
                raise OwnershipError(
                    "БД принадлежит другому аккаунту"
                )

            if version == INVENTORY_SCHEMA_VERSION:
                if owner is None:
                    raise OwnershipError(
                        "Отсутствуют данные владельца"
                    )

                return {
                    "migrated": False,
                    "corrected_sales": 0,
                    "backup_path": None
                }

            _check_integrity(db)

            backup_path = _create_migration_backup(
                db_path
            )

            _bind_owner(db, state)

            rows = db.execute(
                SALE_TOTALS_SQL
            ).fetchall()

            db.executemany("""
                UPDATE sales
                SET total_buyer_paid = ?
                WHERE id = ?
            """, [
                (total, sale_id)
                for sale_id, total in rows
            ])

            if db.execute(
                SALE_TOTALS_SQL
            ).fetchone() is not None:
                raise MigrationError(
                    "Не удалось пересчитать продажи"
                )

            _check_integrity(db)

            db.execute(
                f"PRAGMA user_version = "
                f"{INVENTORY_SCHEMA_VERSION}"
            )

            return {
                "migrated": True,
                "corrected_sales": len(rows),
                "backup_path": backup_path
            }