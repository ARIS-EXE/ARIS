"""Shared ARIS v1 wire format. No private keys or signing operations."""

import base64
import binascii
import json
import re
import uuid
from datetime import datetime, timezone

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

FORMAT_VERSION = 1
PRODUCT = "ARIS"
REQUEST_PREFIX = "ARIS-REQ-1."
LICENSE_PREFIX = "ARIS-LIC-1."
REQUEST_TYPES = frozenset(("purchase", "renewal"))
REQUESTED_MONTHS = frozenset((3, 6, 12))
MAX_TOKEN_LENGTH = 8192

_REQUEST_FIELDS = frozenset((
    "format_version", "request_id", "email", "created_at",
    "request_type", "requested_months",
))
_LICENSE_FIELDS = frozenset((
    "format_version", "license_id", "request_id", "email",
    "issued_at", "expires_at", "product",
))
_UTC_PATTERN = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]{1,6})?\+00:00"
)


class LicenseFormatError(ValueError):
    """Invalid request, license or signature."""


def normalize_email(email):
    # Same normalization rules as ARIS profile_manager.
    if not isinstance(email, str):
        raise LicenseFormatError("Некорректный email")
    email = email.strip().lower()
    if len(email) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise LicenseFormatError("Некорректный email")
    return email


def _check_uuid4(value):
    if not isinstance(value, str):
        raise LicenseFormatError("Некорректный UUID4")
    try:
        parsed = uuid.UUID(value)
    except ValueError as exc:
        raise LicenseFormatError("Некорректный UUID4") from exc
    if parsed.version != 4 or str(parsed) != value:
        raise LicenseFormatError("Некорректный UUID4")


def parse_utc(value):
    if not isinstance(value, str) or not _UTC_PATTERN.fullmatch(value):
        raise LicenseFormatError("Дата должна быть в формате ISO 8601 UTC (+00:00)")
    try:
        return datetime.fromisoformat(value)
    except ValueError as exc:
        raise LicenseFormatError("Некорректная дата") from exc


def _check_fields(payload, fields):
    if not isinstance(payload, dict) or set(payload) != fields:
        raise LicenseFormatError("Некорректный состав полей")
    if type(payload["format_version"]) is not int or payload["format_version"] != FORMAT_VERSION:
        raise LicenseFormatError("Неподдерживаемая версия формата")
    if normalize_email(payload["email"]) != payload["email"]:
        raise LicenseFormatError("Email не нормализован")
    _check_uuid4(payload["request_id"])


def validate_request(payload):
    _check_fields(payload, _REQUEST_FIELDS)
    kind = payload["request_type"]
    if not isinstance(kind, str) or kind not in REQUEST_TYPES:
        raise LicenseFormatError("Некорректный тип запроса")
    months = payload["requested_months"]
    if type(months) is not int or months not in REQUESTED_MONTHS:
        raise LicenseFormatError("Некорректный срок подписки")
    parse_utc(payload["created_at"])
    return dict(payload)


def validate_license(payload):
    _check_fields(payload, _LICENSE_FIELDS)
    _check_uuid4(payload["license_id"])
    if payload["product"] != PRODUCT:
        raise LicenseFormatError("Лицензия предназначена для другой программы")
    issued = parse_utc(payload["issued_at"])
    expires = parse_utc(payload["expires_at"])
    if expires <= issued:
        raise LicenseFormatError("Срок окончания должен быть позже даты выдачи")
    return dict(payload)


def _encode64(raw):
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _decode64(value):
    if not re.fullmatch(r"[A-Za-z0-9_-]+", value):
        raise LicenseFormatError("Некорректное кодирование Base64URL")
    try:
        raw = base64.b64decode(value + "=" * (-len(value) % 4), altchars=b"-_", validate=True)
    except (ValueError, binascii.Error) as exc:
        raise LicenseFormatError("Некорректное кодирование Base64URL") from exc
    if _encode64(raw) != value:
        raise LicenseFormatError("Неканоническое кодирование Base64URL")
    return raw


def _encode_payload(payload):
    try:
        raw = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                         separators=(",", ":"), allow_nan=False).encode("utf-8")
    except (TypeError, ValueError, UnicodeError) as exc:
        raise LicenseFormatError("Некорректные данные JSON") from exc
    return _encode64(raw)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise LicenseFormatError("Повторное поле JSON")
        result[key] = value
    return result


def _reject_constant(value):
    raise LicenseFormatError("Недопустимое значение JSON")


def _decode_payload(segment):
    try:
        return json.loads(_decode64(segment).decode("utf-8"),
                          object_pairs_hook=_unique_object,
                          parse_constant=_reject_constant)
    except LicenseFormatError:
        raise
    except (ValueError, RecursionError) as exc:
        raise LicenseFormatError("Некорректные данные JSON") from exc


def _check_token(token):
    if not isinstance(token, str) or len(token) > MAX_TOKEN_LENGTH:
        raise LicenseFormatError("Некорректная длина или тип ключа")
    return token.strip()


def create_request(email, request_type, requested_months=12, *, now=None):
    """Create request data; persist it in ARIS before displaying its token."""
    moment = datetime.now(timezone.utc) if now is None else now
    if not isinstance(moment, datetime) or moment.utcoffset() is None:
        raise LicenseFormatError("Время должно содержать часовой пояс")
    return validate_request({
        "format_version": FORMAT_VERSION,
        "request_id": str(uuid.uuid4()),
        "email": normalize_email(email),
        "created_at": moment.astimezone(timezone.utc).isoformat(),
        "request_type": request_type,
        "requested_months": requested_months,
    })


def encode_request(payload):
    return _check_token(REQUEST_PREFIX + _encode_payload(validate_request(payload)))


def decode_request(token):
    token = _check_token(token)
    if not token.startswith(REQUEST_PREFIX):
        raise LicenseFormatError("Неподдерживаемый формат запроса")
    return validate_request(_decode_payload(token[len(REQUEST_PREFIX):]))


def license_signing_message(payload):
    """Exact bytes to be signed by the separate administrative module."""
    message = LICENSE_PREFIX + _encode_payload(validate_license(payload))
    _check_token(message + "." + "A" * 86)
    return message.encode("ascii")


def verify_license(token, public_key):
    """Verify Ed25519 signature and wire format, not entitlement or activation."""
    if not isinstance(public_key, Ed25519PublicKey):
        raise LicenseFormatError("Некорректный открытый ключ Ed25519")
    token = _check_token(token)
    if not token.startswith(LICENSE_PREFIX):
        raise LicenseFormatError("Неподдерживаемый формат лицензии")
    parts = token[len(LICENSE_PREFIX):].split(".")
    if len(parts) != 2:
        raise LicenseFormatError("Некорректная структура лицензии")
    payload_segment, signature_segment = parts
    signature = _decode64(signature_segment)
    if len(signature) != 64:
        raise LicenseFormatError("Некорректная длина подписи")
    # Check the alphabet before ASCII conversion; verify the original bytes.
    if not re.fullmatch(r"[A-Za-z0-9_-]+", payload_segment):
        raise LicenseFormatError("Некорректное кодирование Base64URL")
    message = (LICENSE_PREFIX + payload_segment).encode("ascii")
    try:
        public_key.verify(signature, message)
    except InvalidSignature as exc:
        raise LicenseFormatError("Недействительная цифровая подпись") from exc
    return validate_license(_decode_payload(payload_segment))
