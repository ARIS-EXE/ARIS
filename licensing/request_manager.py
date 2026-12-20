from contextlib import closing
from pathlib import Path

from app_paths import PROFILE_DB_PATH
from licensing.profile_database import get_profile_connection
from licensing.profile_manager import _read_profile
from licensing.security import protect_data, unprotect_data
from licensing.trial_manager import (
    _check_trial_status,
    CLOCK_ROLLBACK,
)
from licensing.license_format import (
    create_request,
    encode_request,
    validate_request,
    parse_utc,
)


class RequestDataError(ValueError):
    pass


_REQUEST_PURPOSE = "activation_request"


def _get_account(db):
    state = _read_profile(db)
    if state is None:
        raise RequestDataError("Профиль пользователя не создан")
    return state["profile"]


def _read_requests(db, account):
    rows = db.execute("""
        SELECT request_id, profile_id, protected_data
        FROM activation_requests
    """).fetchall()

    result = []

    for request_id, profile_id, protected in rows:
        try:
            data = unprotect_data(protected, _REQUEST_PURPOSE)

            if set(data) != {"account_id", "request"}:
                raise ValueError("Invalid request record")

            request = validate_request(data["request"])

            if (
                profile_id != 1
                or data["account_id"] != account["account_id"]
                or request["email"] != account["email"]
                or request["request_id"] != request_id
            ):
                raise ValueError("Request account or ID mismatch")

            result.append({
                **request,
                "token": encode_request(request),
            })

        except (ValueError, TypeError, KeyError) as exc:
            raise RequestDataError(
                "Данные сохранённого запроса повреждены "
                "или не соответствуют аккаунту"
            ) from exc

    return sorted(
        result,
        key=lambda item: (
            parse_utc(item["created_at"]),
            item["request_id"],
        ),
        reverse=True,
    )


def create_activation_request(
    request_type,
    requested_months=12,
    db_path=PROFILE_DB_PATH,
    *,
    now=None,
):
    if not Path(db_path).is_file():
        raise FileNotFoundError("БД профиля не найдена")

    with closing(get_profile_connection(db_path)) as db, db:
        db.execute("BEGIN IMMEDIATE")

        account = _get_account(db)
        _read_requests(db, account)

        trial = _check_trial_status(
            db, now=now
        )

        if trial["status"] == CLOCK_ROLLBACK:
            raise RequestDataError(
                "Некорректное системное время"
            )

        request = create_request(
            account["email"],
            request_type,
            requested_months,
            now=parse_utc(trial["checked_at"]),
        )

        token = encode_request(request)

        protected = protect_data({
            "account_id": account["account_id"],
            "request": request,
        }, _REQUEST_PURPOSE)

        db.execute("""
            INSERT INTO activation_requests (
                request_id,
                profile_id,
                protected_data
            )
            VALUES (?, 1, ?)
        """, (
            request["request_id"],
            protected,
        ))

        return {
            **request,
            "token": token,
        }


def list_activation_requests(db_path=PROFILE_DB_PATH):
    if not Path(db_path).is_file():
        raise FileNotFoundError("БД профиля не найдена")

    with closing(get_profile_connection(db_path)) as db, db:
        db.execute("BEGIN")

        account = _get_account(db)

        return _read_requests(db, account)