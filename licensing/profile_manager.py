import re
import uuid
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app_paths import PROFILE_DB_PATH
from licensing.profile_database import (
    PROFILE_SCHEMA_VERSION,
    get_profile_connection,
    initialize_profile_database,
)
from licensing.security import (
    protect_data,
    unprotect_data,
)


ACCOUNT_NAMESPACE = uuid.UUID(
    "cd25f12c-5221-4be0-bafa-48dd773ae62b"
)

TRIAL_DAYS = 90


class ProfileDataError(ValueError):
    pass


class ProfileAlreadyExistsError(ValueError):
    pass


def normalize_email(email):
    if not isinstance(email, str):
        raise ValueError(
            "Некорректный адрес электронной почты"
        )

    email = email.strip().lower()

    if len(email) > 254 or not re.fullmatch(
        r"[^@\s]+@[^@\s]+\.[^@\s]+",
        email
    ):
        raise ValueError(
            "Некорректный адрес электронной почты"
        )

    return email


def generate_account_id(email):
    return str(
        uuid.uuid5(
            ACCOUNT_NAMESPACE,
            normalize_email(email)
        )
    )


def _parse_utc(value):
    date = datetime.fromisoformat(value)

    if date.utcoffset() != timedelta(0):
        raise ValueError("Expected UTC timestamp")

    return date

def _read_profile(db):
    version = db.execute("PRAGMA user_version").fetchone()[0]

    if version != PROFILE_SCHEMA_VERSION:
        raise ProfileDataError(
            f"Неподдерживаемая версия БД профиля: {version}"
        )

    profile_row = db.execute("""
        SELECT protected_data
        FROM profile
        WHERE id = 1
    """).fetchone()

    trial_row = db.execute("""
        SELECT protected_data
        FROM trial
        WHERE profile_id = 1
    """).fetchone()

    if profile_row is None and trial_row is None:
        if (
            db.execute(
                "SELECT 1 FROM licenses LIMIT 1"
            ).fetchone()
            or db.execute(
                "SELECT 1 FROM activation_requests LIMIT 1"
            ).fetchone()
        ):
            raise ProfileDataError(
                "Обнаружены данные без профиля"
            )

        return None

    if profile_row is None or trial_row is None:
        raise ProfileDataError(
            "Данные профиля неполные"
        )

    try:
        profile = unprotect_data(
            profile_row[0], "profile"
        )

        trial = unprotect_data(
            trial_row[0], "trial"
        )

        if set(profile) != {
            "email",
            "account_id",
            "registered_at",
        }:
            raise ValueError("Invalid profile fields")

        if set(trial) != {
            "email",
            "account_id",
            "started_at",
            "expires_at",
            "last_seen_at",
        }:
            raise ValueError("Invalid trial fields")

        email = profile["email"]
        account_id = profile["account_id"]

        if (
            email != normalize_email(email)
            or account_id != generate_account_id(email)
            or trial["email"] != email
            or trial["account_id"] != account_id
        ):
            raise ValueError("Account mismatch")

        _parse_utc(profile["registered_at"])

        started = _parse_utc(trial["started_at"])
        expires = _parse_utc(trial["expires_at"])
        last_seen = _parse_utc(trial["last_seen_at"])

        if (
            expires != started + timedelta(days=TRIAL_DAYS)
            or last_seen < started
        ):
            raise ValueError("Invalid trial timestamps")

    except (
        ValueError,
        KeyError,
        TypeError,
        OverflowError
    ) as exc:
        raise ProfileDataError(
            "Данные профиля или пробного периода некорректны"
        ) from exc

    return {
        "profile": profile,
        "trial": trial
    }


def load_profile(db_path=PROFILE_DB_PATH):
    if not Path(db_path).is_file():
        raise FileNotFoundError(
            "БД профиля не найдена"
        )

    with closing(get_profile_connection(db_path)) as db:
        with db:
            db.execute("BEGIN")

            return _read_profile(db)


def create_profile(email, db_path=PROFILE_DB_PATH):
    email = normalize_email(email)
    account_id = generate_account_id(email)

    initialize_profile_database(db_path)

    with closing(get_profile_connection(db_path)) as db:
        with db:
            db.execute("BEGIN IMMEDIATE")

            if _read_profile(db) is not None:
                raise ProfileAlreadyExistsError(
                    "Профиль уже существует"
                )

            now = datetime.now(timezone.utc)

            profile = {
                "email": email,
                "account_id": account_id,
                "registered_at": now.isoformat(),
            }

            trial = {
                "email": email,
                "account_id": account_id,
                "started_at": now.isoformat(),
                "expires_at": (
                    now + timedelta(days=TRIAL_DAYS)
                ).isoformat(),
                "last_seen_at": now.isoformat(),
            }

            db.execute("""
                INSERT INTO profile (
                    id,
                    protected_data
                )
                VALUES (1, ?)
            """, (
                protect_data(profile, "profile"),
            ))

            db.execute("""
                INSERT INTO trial (
                    profile_id,
                    protected_data
                )
                VALUES (1, ?)
            """, (
                protect_data(trial, "trial"),
            ))

            return {
                "profile": profile,
                "trial": trial
            }