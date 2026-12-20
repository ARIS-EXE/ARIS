import base64
import hashlib
import sqlite3
import tempfile
import unittest
import uuid
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from licensing import activation_manager as manager

from licensing.license_format import (
    LicenseFormatError,
    license_signing_message,
    verify_license,
)

from licensing.license_file import save_license_file
from licensing.profile_manager import create_profile
from licensing.request_manager import create_activation_request


class ActivationManagerTests(unittest.TestCase):

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)

        self.path = Path(temp.name) / "profile.db"

        self.private = Ed25519PrivateKey.generate()
        self.public = self.private.public_key()

        self.now = datetime(
            2028, 1, 1,
            tzinfo=timezone.utc
        )

        create_profile(
            "user@example.com",
            self.path
        )

        self.request = create_activation_request(
            "purchase",
            12,
            self.path,
            now=self.now
        )

    def token(self, **changes):
        item = {
            "format_version": 1,
            "license_id": str(uuid.uuid4()),
            "request_id": self.request["request_id"],
            "email": self.request["email"],
            "issued_at": self.now.isoformat(),
            "expires_at": (
                self.now + timedelta(days=365)
            ).isoformat(),
            "product": "ARIS",
        }

        item.update(changes)

        message = license_signing_message(item)

        signature = base64.urlsafe_b64encode(
            self.private.sign(message)
        ).decode("ascii").rstrip("=")

        return message.decode("ascii") + "." + signature

    def activate(self, token):
        return manager.activate_license(
            token,
            self.path,
            public_key=self.public,
            now=self.now
        )

    def history(self):
        return manager.list_licenses(
            self.path,
            public_key=self.public
        )

    def test_activation_and_duplicate(self):
        token = self.token()

        item = self.activate(
            "\n" + token + "\n"
        )

        self.assertEqual(
            self.history(), [item]
        )

        with self.assertRaises(
            manager.LicenseActivationError
        ):
            self.activate(token)

        self.assertEqual(
            self.history(), [item]
        )

    def test_used_request(self):
        item = self.activate(self.token())

        with self.assertRaises(
            manager.LicenseActivationError
        ):
            self.activate(self.token())

        self.assertEqual(
            self.history(), [item]
        )

    def test_invalid_signature(self):
        message, sig = self.token().rsplit(".", 1)

        changed = (
            "B" if sig[0] == "A" else "A"
        ) + sig[1:]

        with self.assertRaises(LicenseFormatError):
            self.activate(
                message + "." + changed
            )

        self.assertEqual(self.history(), [])

    def test_wrong_account_or_request(self):
        for changes in (
            {"email": "other@example.com"},
            {"request_id": str(uuid.uuid4())},
        ):
            with self.subTest(changes=changes):
                with self.assertRaises(
                    manager.LicenseActivationError
                ):
                    self.activate(
                        self.token(**changes)
                    )

        self.assertEqual(self.history(), [])

    def test_expired_or_future(self):
        for issued, expires in (
            (
                self.now - timedelta(days=1),
                self.now
            ),
            (
                self.now + timedelta(days=1),
                self.now + timedelta(days=2)
            ),
        ):
            with self.subTest(issued=issued):
                with self.assertRaises(
                    manager.LicenseActivationError
                ):
                    self.activate(
                        self.token(
                            issued_at=issued.isoformat(),
                            expires_at=expires.isoformat()
                        )
                    )

        self.assertEqual(self.history(), [])

    def test_import_file(self):
        path = self.path.with_suffix(".arislic")

        save_license_file(
            path, self.token()
        )

        item = manager.activate_license_file(
            path,
            self.path,
            public_key=self.public,
            now=self.now
        )

        self.assertEqual(
            self.history(), [item]
        )

    def test_damaged_history(self):
        self.activate(self.token())

        with closing(
            sqlite3.connect(self.path)
        ) as db, db:
            db.execute(
                "UPDATE licenses "
                "SET signed_token = 'damaged'"
            )

        with self.assertRaises(
            manager.LicenseActivationError
        ):
            self.history()

        with self.assertRaises(
            manager.LicenseActivationError
        ):
            self.activate(self.token())

    def test_conflicting_history(self):
        self.activate(self.token())

        token = self.token()

        item = verify_license(
            token, self.public
        )

        with closing(
            sqlite3.connect(self.path)
        ) as db, db:
            db.execute("""
                INSERT INTO licenses
                VALUES (?, 1, ?)
            """, (
                item["license_id"],
                token
            ))

        with self.assertRaises(
            manager.LicenseActivationError
        ):
            self.history()

    def test_public_key_pin(self):
        raw = self.public.public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo
        )

        path = self.path.with_suffix(".pem")
        path.write_bytes(raw)

        with patch.object(
            manager,
            "PUBLIC_KEY_PATH",
            path
        ), patch.object(
            manager,
            "PUBLIC_KEY_SHA256",
            hashlib.sha256(raw).hexdigest()
        ):
            key = manager.load_public_key()

            self.assertEqual(
                key.public_bytes(
                    serialization.Encoding.PEM,
                    serialization.PublicFormat.SubjectPublicKeyInfo
                ),
                raw
            )

            path.write_bytes(raw + b"\n")

            with self.assertRaises(
                manager.LicenseActivationError
            ):
                manager.load_public_key()

    def test_missing_database(self):
        path = self.path.with_name("missing.db")

        with self.assertRaises(FileNotFoundError):
            manager.activate_license(
                self.token(),
                path,
                public_key=self.public,
                now=self.now
            )

        self.assertFalse(path.exists())


if __name__ == "__main__":
    unittest.main()