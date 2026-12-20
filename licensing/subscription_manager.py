import sqlite3

from contextlib import closing
from math import ceil
from pathlib import Path

from app_paths import PROFILE_DB_PATH

from licensing.trial_manager import (
    _check_trial_status,
    TRIAL_ACTIVE,
    CLOCK_ROLLBACK,
)

from licensing import activation_manager

from licensing.profile_database import (
    get_profile_connection,
)

from licensing.request_manager import (
    _get_account,
    _read_requests,
)

from licensing.license_format import parse_utc


PAID_ACTIVE = "PAID_ACTIVE"
FREE = "FREE"
SUBSCRIPTION_ERROR = "SUBSCRIPTION_ERROR"


_STATUS_ERRORS = (
    OSError,
    sqlite3.Error,
    ValueError,
    TypeError,
    KeyError,
    OverflowError,
    RecursionError,
)


def check_subscription_status(
    profile_db_path=PROFILE_DB_PATH,
    *,
    public_key=None,
    now=None,
):
    """
    Определяет состояние подписки ARIS
    и доступность платных функций.
    """

    result = {
        "status": SUBSCRIPTION_ERROR,
        "premium_access": False,
        "trial": None,
        "paid_expires_at": None,
        "access_expires_at": None,
        "remaining_days": 0,
        "error": None,
    }

    try:
        if not Path(profile_db_path).is_file():
            raise FileNotFoundError(
                "БД профиля не найдена"
            )

        with closing(
            get_profile_connection(profile_db_path)
        ) as db, db:

            db.execute("BEGIN IMMEDIATE")

            trial = _check_trial_status(
                db, now=now
            )

            result["trial"] = trial

            if trial["status"] == CLOCK_ROLLBACK:
                result["status"] = CLOCK_ROLLBACK
                return result

            try:
                key = (
                    activation_manager.load_public_key()
                    if public_key is None
                    else public_key
                )

                account = _get_account(db)

                requests = _read_requests(
                    db, account
                )

                licenses = activation_manager._read_licenses(
                    db, account, requests, key
                )

            except _STATUS_ERRORS as exc:
                result["error"] = (
                    str(exc) or type(exc).__name__
                )
                return result

        current_time = parse_utc(
            trial["checked_at"]
        )

        paid_expires = max(
            (
                parse_utc(item["expires_at"])
                for item in licenses
                if parse_utc(item["issued_at"])
                <= current_time
            ),
            default=None,
        )

        if paid_expires is not None:
            result["paid_expires_at"] = (
                paid_expires.isoformat()
            )

        paid_active = (
            paid_expires is not None
            and paid_expires > current_time
        )

        trial_active = (
            trial["status"] == TRIAL_ACTIVE
        )

        active_dates = []

        if trial_active:
            active_dates.append(
                parse_utc(trial["expires_at"])
            )

        if paid_active:
            active_dates.append(paid_expires)

        if paid_active:
            result["status"] = PAID_ACTIVE

        elif trial_active:
            result["status"] = TRIAL_ACTIVE

        else:
            result["status"] = FREE

        if active_dates:
            access_expires = max(active_dates)

            result["premium_access"] = True

            result["access_expires_at"] = (
                access_expires.isoformat()
            )

            result["remaining_days"] = ceil(
                (
                    access_expires - current_time
                ).total_seconds() / 86400
            )

        return result

    except _STATUS_ERRORS as exc:
        result["status"] = SUBSCRIPTION_ERROR
        result["premium_access"] = False
        result["access_expires_at"] = None
        result["remaining_days"] = 0
        result["error"] = (
            str(exc) or type(exc).__name__
        )

        return result