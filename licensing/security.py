import json

from cryptography.fernet import Fernet, InvalidToken


DATA_FORMAT_VERSION = 1

PORTABLE_DATA_KEY = (
    b"a3QNTzhK3EeILMSrwr-IlPSwuei0u-tU8fKf4iGcIco="
)

_cipher = Fernet(PORTABLE_DATA_KEY)


class ProtectedDataError(ValueError):
    pass


def protect_data(data, purpose):
    if not isinstance(data, dict):
        raise TypeError(
            "Protected data must be a dictionary"
        )

    if not isinstance(purpose, str) or not purpose:
        raise ValueError(
            "Invalid protected data purpose"
        )

    envelope = {
        "version": DATA_FORMAT_VERSION,
        "purpose": purpose,
        "data": data
    }

    raw = json.dumps(
        envelope,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":")
    ).encode("utf-8")

    return _cipher.encrypt(raw)


def unprotect_data(token, purpose):
    if not isinstance(purpose, str) or not purpose:
        raise ValueError(
            "Invalid protected data purpose"
        )

    try:
        if not isinstance(token, bytes):
            raise TypeError(
                "Protected data must be bytes"
            )

        raw = _cipher.decrypt(token)

        envelope = json.loads(
            raw.decode("utf-8")
        )

    except (InvalidToken, TypeError, ValueError) as exc:
        raise ProtectedDataError(
            "Защищённые данные повреждены или изменены"
        ) from exc

    if (
        not isinstance(envelope, dict)
        or envelope.get("version") != DATA_FORMAT_VERSION
        or envelope.get("purpose") != purpose
        or not isinstance(envelope.get("data"), dict)
    ):
        raise ProtectedDataError(
            "Неверный формат или назначение "
            "защищённых данных"
        )

    return envelope["data"]