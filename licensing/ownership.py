import sqlite3
import uuid
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app_paths import DB_PATH, PROFILE_DB_PATH
from licensing.profile_manager import (
    generate_account_id,
    normalize_email,
    load_profile,
)
from licensing.security import protect_data, unprotect_data


class OwnershipError(ValueError):
    pass


def _connect_inventory(db_path, mode):
    path = Path(db_path).resolve()

    if not path.is_file():
        raise FileNotFoundError(
            "Товарная БД не найдена"
        )

    return sqlite3.connect(
        path.as_uri() + "?mode=" + mode,
        uri=True
    )


def _read_owner(db):
    tables = {
        row[0] for row in db.execute("""
            SELECT name FROM sqlite_master
            WHERE type = 'table'
        """)
    }

    required = {
        "products",
        "instances",
        "purchases",
        "purchase_items",
        "sales",
        "sale_items"
    }

    if not required.issubset(tables):
        raise OwnershipError(
            "Некорректная структура товарной БД"
        )

    if "database_owner" not in tables:
        version = db.execute(
            "PRAGMA user_version"
        ).fetchone()[0]

        if version != 0:
            raise OwnershipError(
                "Отсутствует таблица владельца БД"
            )

        if db.execute("""
            SELECT 1 FROM sqlite_master
            WHERE name = 'database_owner'
        """).fetchone():
            raise OwnershipError(
                "Некорректная таблица владельца"
            )

        return None

    try:
        rows = db.execute("""
            SELECT id, protected_data
            FROM database_owner
        """).fetchall()

        if len(rows) != 1 or rows[0][0] != 1:
            raise ValueError("Invalid owner row")

        owner = unprotect_data(
            rows[0][1], "database_owner"
        )

        email = owner["email"]

        database_id = uuid.UUID(
            owner["database_id"]
        )

        if (
            owner["binding_version"] != 1
            or email != normalize_email(email)
            or owner["account_id"] != generate_account_id(email)
            or database_id.version != 4
            or str(database_id) != owner["database_id"]
        ):
            raise ValueError("Invalid owner identity")

        for key in ("trial_started_at", "bound_at"):
            date = datetime.fromisoformat(owner[key])

            if date.utcoffset() != timedelta(0):
                raise ValueError("Expected UTC timestamp")

    except (
        sqlite3.Error,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        OverflowError
    ) as exc:
        raise OwnershipError(
            "Данные владельца БД повреждены"
        ) from exc

    return owner


def read_database_owner(db_path=DB_PATH):
    with closing(
        _connect_inventory(db_path, "ro")
    ) as db:
        with db:
            db.execute("BEGIN")

            return _read_owner(db)


def _bind_owner(db, state):
    profile = state["profile"]
    trial = state["trial"]

    owner = _read_owner(db)

    if owner is not None:
        if (
            owner["email"] != profile["email"]
            or owner["account_id"] != profile["account_id"]
        ):
            raise OwnershipError(
                "БД принадлежит другому аккаунту"
            )

        return owner

    owner = {
        "binding_version": 1,
        "email": profile["email"],
        "account_id": profile["account_id"],
        "database_id": str(uuid.uuid4()),
        "trial_started_at": trial["started_at"],
        "bound_at": datetime.now(
            timezone.utc
        ).isoformat(),
    }

    db.execute("""
        CREATE TABLE database_owner (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            protected_data BLOB NOT NULL
        )
    """)

    db.execute("""
        INSERT INTO database_owner (
            id,
            protected_data
        )
        VALUES (1, ?)
    """, (
        protect_data(owner, "database_owner"),
    ))

    return owner


def bind_database_to_profile(
    db_path=DB_PATH,
    profile_db_path=PROFILE_DB_PATH
):
    state = load_profile(profile_db_path)

    if state is None:
        raise OwnershipError(
            "Профиль ещё не создан"
        )

    with closing(
        _connect_inventory(db_path, "rw")
    ) as db:
        with db:
            db.execute("BEGIN IMMEDIATE")

            return _bind_owner(db, state)