import base64
import uuid
import tempfile
from datetime import datetime, timedelta, timezone
import unittest
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from licensing.license_format import (
    create_request, license_signing_message, LicenseFormatError, MAX_TOKEN_LENGTH,
)
from licensing.license_file import save_license_file, load_license_file


class LicenseFileTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        private = Ed25519PrivateKey.generate()
        self.public = private.public_key()
        now = datetime(2026, 12, 18, tzinfo=timezone.utc)
        request = create_request('test@example.com', 'purchase', now=now)
        payload = {
            'format_version': 1,
            'license_id': str(uuid.uuid4()),
            'request_id': request['request_id'],
            'email': request['email'],
            'issued_at': now.isoformat(),
            'expires_at': (now + timedelta(days=365)).isoformat(),
            'product': 'ARIS',
        }
        message = license_signing_message(payload)
        signature = base64.urlsafe_b64encode(private.sign(message)).decode('ascii').rstrip('=')
        self.token = message.decode('ascii') + '.' + signature
        self.path = self.root / 'ARIS_License.arislic'

    def test_exact_token_round_trip(self):
        save_license_file(self.path, self.token)
        self.assertEqual(self.path.read_bytes(), self.token.encode('ascii'))
        self.assertEqual(load_license_file(self.path, self.public), self.token)

    def test_existing_file_not_overwritten(self):
        self.path.write_bytes(b'original')
        with self.assertRaises(FileExistsError):
            save_license_file(self.path, self.token)
        self.assertEqual(self.path.read_bytes(), b'original')

    def test_wrong_extension(self):
        with self.assertRaises(LicenseFormatError):
            save_license_file(self.root / 'license.txt', self.token)
        self.assertFalse((self.root / 'license.txt').exists())

    def test_invalid_token_not_saved(self):
        with self.assertRaises(LicenseFormatError):
            save_license_file(self.path, 'not a license')
        self.assertFalse(self.path.exists())

    def test_wrong_public_key(self):
        save_license_file(self.path, self.token)
        with self.assertRaises(LicenseFormatError):
            load_license_file(self.path, Ed25519PrivateKey.generate().public_key())

    def test_tampered_signature(self):
        prefix, signature = self.token.rsplit('.', 1)
        self.path.write_text(prefix + '.' + ('B' if signature[0] == 'A' else 'A') + signature[1:], encoding='ascii')
        with self.assertRaises(LicenseFormatError):
            load_license_file(self.path, self.public)

    def test_oversized_file(self):
        self.path.write_bytes(b'A' * (MAX_TOKEN_LENGTH + 1))
        with self.assertRaises(LicenseFormatError):
            load_license_file(self.path, self.public)

    def test_non_ascii_file(self):
        self.path.write_bytes(b'\xff\xfe')
        with self.assertRaises(LicenseFormatError):
            load_license_file(self.path, self.public)

    def test_outer_whitespace(self):
        self.path.write_bytes(b'\r\n' + self.token.encode('ascii') + b'\r\n')
        self.assertEqual(load_license_file(self.path, self.public), self.token)


if __name__ == '__main__':
    unittest.main()
