import base64
import shutil
import sqlite3
import tempfile
import unittest
import uuid

from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
)

from backup.profile_merge import (
    ProfileMergeError,
    merge_profile_for_restore,
)

from licensing.profile_manager import (
    create_profile,
    load_profile,
)

from licensing.request_manager import (
    create_activation_request,
    list_activation_requests,
)

from licensing.activation_manager import (
    activate_license,
    list_licenses,
    LicenseActivationError,
)

from licensing.license_format import license_signing_message

from licensing.security import (
    protect_data,
    unprotect_data,
)


class ProfileMergeTests(unittest.TestCase):

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)

        root = Path(temp.name)

        self.current = root / "current.db"
        self.archive = root / "archive.db"
        self.output = root / "merged.db"

        create_profile(
            "user@example.com",
            self.current
        )

        self.private = Ed25519PrivateKey.generate()
        self.public = self.private.public_key()

        self.now = datetime.now(timezone.utc)

    def request(self, path):
        return create_activation_request(
            "purchase",
            12,
            path,
            now=self.now
        )

    def issue(
        self,
        path,
        request=None,
        license_id=None
    ):
        if request is None:
            request = self.request(path)

        payload = {
            "format_version": 1,
            "license_id": (
                license_id or str(uuid.uuid4())
            ),
            "request_id": request["request_id"],
            "email": request["email"],
            "issued_at": self.now.isoformat(),
            "expires_at": (
                self.now + timedelta(days=365)
            ).isoformat(),
            "product": "ARIS",
        }

        message = license_signing_message(payload)

        signature = base64.urlsafe_b64encode(
            self.private.sign(message)
        ).decode("ascii").rstrip("=")

        token = (
            message.decode("ascii")
            + "."
            + signature
        )

        return activate_license(
            token,
            path,
            public_key=self.public,
            now=self.now
        )

    def snapshot(self):
        shutil.copyfile(
            self.current,
            self.archive
        )

    def merge(self, archive):
        return merge_profile_for_restore(
            self.current,
            archive,
            self.output,
            public_key=self.public
        )

    def licenses(self, path):
        return list_licenses(
            path,
            public_key=self.public
        )

    def assert_rejected(self):
        before = (
            self.current.read_bytes(),
            self.archive.read_bytes()
        )

        with self.assertRaises(ProfileMergeError):
            self.merge(self.archive)

        self.assertFalse(
            self.output.exists()
        )

        self.assertEqual(
            before,
            (
                self.current.read_bytes(),
                self.archive.read_bytes()
            )
        )

    def test_union_and_duplicate(self):
        shared = self.issue(self.current)

        self.snapshot()

        newer = self.issue(self.current)
        archived = self.issue(self.archive)

        pending = self.request(self.archive)

        before = (
            self.current.read_bytes(),
            self.archive.read_bytes()
        )

        self.merge(self.archive)

        self.assertEqual(
            {
                x["license_id"]: x
                for x in self.licenses(self.output)
            },
            {
                x["license_id"]: x
                for x in (shared, newer, archived)
            }
        )

        self.assertEqual(
            len(
                list_activation_requests(
                    self.output
                )
            ),
            4
        )

        self.assertIn(
            pending,
            list_activation_requests(self.output)
        )

        self.assertEqual(
            before,
            (
                self.current.read_bytes(),
                self.archive.read_bytes()
            )
        )

        with self.assertRaises(
            LicenseActivationError
        ):
            activate_license(
                archived["token"],
                self.output,
                public_key=self.public,
                now=self.now
            )

    def test_legacy_preserves_history(self):
        item = self.issue(self.current)

        self.merge(None)

        self.assertEqual(
            self.licenses(self.output),
            [item]
        )

        self.assertEqual(
            load_profile(self.output),
            load_profile(self.current)
        )

        self.assertEqual(
            list_activation_requests(self.output),
            list_activation_requests(self.current)
        )

    def test_request_conflict(self):
        self.request(self.current)
        self.snapshot()

        with closing(
            sqlite3.connect(self.archive)
        ) as db, db:

            protected = db.execute("""
                SELECT protected_data
                FROM activation_requests
            """).fetchone()[0]

            data = unprotect_data(
                protected,
                "activation_request"
            )

            data["request"]["requested_months"] = 6

            db.execute("""
                UPDATE activation_requests
                SET protected_data = ?
            """, (
                protect_data(
                    data,
                    "activation_request"
                ),
            ))

        self.assert_rejected()

    def test_license_id_conflict(self):
        self.snapshot()

        item = self.issue(self.current)

        self.issue(
            self.archive,
            license_id=item["license_id"]
        )

        self.assert_rejected()

    def test_request_used_twice(self):
        request = self.request(self.current)

        self.snapshot()

        self.issue(self.current, request)
        self.issue(self.archive, request)

        self.assert_rejected()

    def test_damaged_signature(self):
        self.snapshot()

        item = self.issue(self.archive)

        message, signature = (
            item["token"].rsplit(".", 1)
        )

        signature = (
            "B" if signature[0] == "A" else "A"
        ) + signature[1:]

        with closing(
            sqlite3.connect(self.archive)
        ) as db, db:

            db.execute("""
                UPDATE licenses
                SET signed_token = ?
            """, (
                message + "." + signature,
            ))

        self.assert_rejected()

    def test_damaged_current_request(self):
        self.snapshot()

        self.request(self.current)

        with closing(
            sqlite3.connect(self.current)
        ) as db, db:

            db.execute("""
                UPDATE activation_requests
                SET protected_data = ?
            """, (
                b"bad",
            ))

        self.assert_rejected()

    def test_other_account(self):
        create_profile(
            "other@example.com",
            self.archive
        )

        self.assert_rejected()

    def test_no_overwrite(self):
        self.output.write_bytes(b"keep")

        with self.assertRaises(FileExistsError):
            self.merge(None)

        self.assertEqual(
            self.output.read_bytes(),
            b"keep"
        )


if __name__ == "__main__":
    unittest.main()