import hashlib
from contextlib import closing
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from app_paths import PROFILE_DB_PATH
from licensing.profile_database import get_profile_connection
from licensing.request_manager import _get_account, _read_requests
from licensing.license_format import parse_utc, verify_license
from licensing.license_file import load_license_file
from licensing.trial_manager import (
    _check_trial_status,
    CLOCK_ROLLBACK,
)

PUBLIC_KEY_PATH = Path(__file__).with_name("public_key.pem")

PUBLIC_KEY_SHA256 = (
    "91b6bf44068d6b67b8e9367d8d8ef867ce0153758376d4126a76f8aec73a0f33"
)


class LicenseActivationError(ValueError):
    pass


def load_public_key():
    with PUBLIC_KEY_PATH.open("rb") as stream:
        raw = stream.read(4097)

    if hashlib.sha256(raw).hexdigest() != PUBLIC_KEY_SHA256:
        raise LicenseActivationError(
            "Открытый ключ ARIS не соответствует оригиналу"
        )

    key = serialization.load_pem_public_key(raw)

    if not isinstance(key, Ed25519PublicKey):
        raise LicenseActivationError(
            "Ожидался открытый ключ Ed25519"
        )

    return key


def _read_licenses(db, account, requests, public_key):
    request_ids = {
        item["request_id"] for item in requests
    }

    used_requests = set()
    result = []

    rows = db.execute("""
        SELECT license_id, profile_id, signed_token
        FROM licenses
    """).fetchall()

    for license_id, profile_id, token in rows:
        try:
            item = verify_license(token, public_key)

            if (
                profile_id != 1
                or item["license_id"] != license_id
                or item["email"] != account["email"]
                or item["request_id"] not in request_ids
                or item["request_id"] in used_requests
            ):
                raise ValueError("License history mismatch")

        except (ValueError, TypeError, KeyError) as exc:
            raise LicenseActivationError(
                "История лицензий повреждена "
                "или не соответствует аккаунту"
            ) from exc

        used_requests.add(item["request_id"])

        result.append({
            **item,
            "token": token.strip(),
        })

    return sorted(
        result,
        key=lambda item: (
            parse_utc(item["issued_at"]),
            item["license_id"]
        ),
        reverse=True
    )


def list_licenses(
    db_path=PROFILE_DB_PATH,
    *,
    public_key=None,
):
    if not Path(db_path).is_file():
        raise FileNotFoundError("БД профиля не найдена")

    key = (
        load_public_key()
        if public_key is None
        else public_key
    )

    with closing(get_profile_connection(db_path)) as db, db:
        db.execute("BEGIN")

        account = _get_account(db)
        requests = _read_requests(db, account)

        return _read_licenses(
            db, account, requests, key
        )


def activate_license(
    token,
    db_path=PROFILE_DB_PATH,
    *,
    public_key=None,
    now=None,
):
    if not Path(db_path).is_file():
        raise FileNotFoundError("БД профиля не найдена")

    key = (
        load_public_key()
        if public_key is None
        else public_key
    )

    item = verify_license(token, key)
    token = token.strip()

    with closing(get_profile_connection(db_path)) as db, db:
        db.execute("BEGIN IMMEDIATE")

        account = _get_account(db)
        requests = _read_requests(db, account)

        history = _read_licenses(
            db, account, requests, key
        )
        try:
            trial = _check_trial_status(
                db, now=now
            )

        except ValueError as exc:
            raise LicenseActivationError(
                str(exc)
            ) from exc

        if trial["status"] == CLOCK_ROLLBACK:
            raise LicenseActivationError(
                "Некорректное системное время"
            )

        moment = parse_utc(
            trial["checked_at"]
        )
        if item["email"] != account["email"]:
            raise LicenseActivationError(
                "Лицензия принадлежит другому аккаунту"
            )

        if not any(
            r["request_id"] == item["request_id"]
            for r in requests
        ):
            raise LicenseActivationError(
                "Запрос на активацию не найден"
            )

        if any(
            r["license_id"] == item["license_id"]
            for r in history
        ):
            raise LicenseActivationError(
                "Лицензия уже активирована"
            )

        if any(
            r["request_id"] == item["request_id"]
            for r in history
        ):
            raise LicenseActivationError(
                "Запрос уже использован"
            )

        if parse_utc(item["issued_at"]) > moment:
            raise LicenseActivationError(
                "Дата выдачи лицензии ещё не наступила"
            )

        if parse_utc(item["expires_at"]) <= moment:
            raise LicenseActivationError(
                "Срок действия лицензии истёк"
            )

        db.execute("""
            INSERT INTO licenses (
                license_id,
                profile_id,
                signed_token
            )
            VALUES (?, 1, ?)
        """, (
            item["license_id"],
            token
        ))

        return {
            **item,
            "token": token
        }


def activate_license_file(
    path,
    db_path=PROFILE_DB_PATH,
    *,
    public_key=None,
    now=None,
):
    key = (
        load_public_key()
        if public_key is None
        else public_key
    )

    token = load_license_file(path, key)

    return activate_license(
        token,
        db_path,
        public_key=key,
        now=now
    )