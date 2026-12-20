"""Portable .arislic files: the existing signed token, without a new wire format.

Export expects a token from the verified administrative journal. Import always
verifies its signature; account/request/expiry checks remain the caller's job.
"""
import re
from pathlib import Path

from licensing.license_format import (
    LICENSE_PREFIX, MAX_TOKEN_LENGTH, LicenseFormatError, verify_license,
)

LICENSE_EXTENSION = '.arislic'


def _path(path):
    path = Path(path)
    if path.suffix.lower() != LICENSE_EXTENSION:
        raise LicenseFormatError('Файл лицензии должен иметь расширение .arislic')
    return path


def _token_bytes(token):
    if (not isinstance(token, str) or len(token) > MAX_TOKEN_LENGTH
            or not re.fullmatch(re.escape(LICENSE_PREFIX) + r'[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+', token)):
        raise LicenseFormatError('Некорректный формат ключа лицензии')
    return token.encode('ascii')


def save_license_file(path, token):
    """Save an already verified token; never replace an existing file."""
    target = _path(path)
    raw = _token_bytes(token)
    stream = target.open('xb')
    try:
        with stream:
            stream.write(raw)
    except OSError:
        # Only remove a file we created ourselves, not a pre-existing file.
        try:
            target.unlink()
        except OSError:
            pass
        raise
    return target


def load_license_file(path, public_key):
    """Read a bounded file and return its token only after signature validation."""
    with _path(path).open('rb') as stream:
        raw = stream.read(MAX_TOKEN_LENGTH + 1)
    if len(raw) > MAX_TOKEN_LENGTH:
        raise LicenseFormatError('Файл лицензии слишком большой')
    try:
        token = raw.decode('ascii').strip()
    except UnicodeDecodeError as exc:
        raise LicenseFormatError('Некорректное содержимое файла лицензии') from exc
    _token_bytes(token)
    verify_license(token, public_key)
    return token
