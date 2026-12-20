import base64
import sqlite3
import tempfile
import unittest
import uuid

from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
)

from licensing.profile_manager import create_profile, load_profile

from licensing.request_manager import (
    create_activation_request,
    list_activation_requests,
    RequestDataError,
)

from licensing.activation_manager import (
    activate_license,
    list_licenses,
    LicenseActivationError,
)

from licensing.license_format import license_signing_message
from licensing.trial_manager import check_trial_status

from licensing.subscription_manager import (
    check_subscription_status,
    TRIAL_ACTIVE,
    PAID_ACTIVE,
    FREE,
    CLOCK_ROLLBACK,
    SUBSCRIPTION_ERROR,
)


class SubscriptionManagerTests(unittest.TestCase):

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)

        self.path = Path(temp.name) / "profile.db"

        self.private = Ed25519PrivateKey.generate()
        self.public = self.private.public_key()

        state = create_profile(
            "user@example.com",
            self.path
        )

        self.start = datetime.fromisoformat(
            state["trial"]["started_at"]
        )

        self.trial_end = datetime.fromisoformat(
            state["trial"]["expires_at"]
        )

        self.now = self.start + timedelta(seconds=1)

    def status(self, now=None):
        return check_subscription_status(
            self.path,
            public_key=self.public,
            now=self.now if now is None else now,
        )

    def request(self, now):
        return create_activation_request(
            "purchase",
            12,
            self.path,
            now=now
        )

    def make_token(self, request, issued, expires):
        payload = {
            "format_version": 1,
            "license_id": str(uuid.uuid4()),
            "request_id": request["request_id"],
            "email": request["email"],
            "issued_at": issued.isoformat(),
            "expires_at": expires.isoformat(),
            "product": "ARIS",
        }

        message = license_signing_message(payload)

        signature = base64.urlsafe_b64encode(
            self.private.sign(message)
        ).decode("ascii").rstrip("=")

        return message.decode("ascii") + "." + signature

    def issue(self, expires, issued=None):
        issued = self.now if issued is None else issued

        request = self.request(issued)

        token = self.make_token(
            request,
            issued,
            expires
        )

        return activate_license(
            token,
            self.path,
            public_key=self.public,
            now=issued
        )

    def test_active_trial(self):
        result = self.status()

        self.assertEqual(
            result["status"], TRIAL_ACTIVE
        )

        self.assertTrue(result["premium_access"])
        self.assertEqual(result["remaining_days"], 90)

    def test_trial_expiration(self):
        result = self.status(self.trial_end)

        self.assertEqual(result["status"], FREE)
        self.assertFalse(result["premium_access"])
        self.assertEqual(result["remaining_days"], 0)

    def test_paid_subscription(self):
        expires = self.start + timedelta(days=120)

        self.issue(expires)

        result = self.status(
            self.start + timedelta(days=100)
        )

        self.assertEqual(
            result["status"], PAID_ACTIVE
        )

        self.assertTrue(result["premium_access"])
        self.assertEqual(result["remaining_days"], 20)

        result = self.status(expires)

        self.assertEqual(result["status"], FREE)
        self.assertFalse(result["premium_access"])

    def test_expired_paid_with_active_trial(self):
        self.issue(
            self.start + timedelta(days=15)
        )

        result = self.status(
            self.start + timedelta(days=20)
        )

        self.assertEqual(
            result["status"], TRIAL_ACTIVE
        )

        self.assertTrue(result["premium_access"])
        self.assertEqual(result["remaining_days"], 70)

    def test_paid_shorter_than_trial(self):
        expires = self.start + timedelta(days=15)

        self.issue(expires)

        result = self.status()

        self.assertEqual(
            result["status"], PAID_ACTIVE
        )

        self.assertEqual(
            result["paid_expires_at"],
            expires.isoformat()
        )

        self.assertEqual(
            result["access_expires_at"],
            self.trial_end.isoformat()
        )

    def test_multiple_licenses(self):
        first = self.start + timedelta(days=120)
        second = self.start + timedelta(days=180)

        self.issue(first)
        self.issue(second)

        result = self.status(
            self.start + timedelta(days=100)
        )

        self.assertEqual(
            result["paid_expires_at"],
            second.isoformat()
        )

        self.assertEqual(result["remaining_days"], 80)

    def test_clock_rollback(self):
        self.issue(
            self.start + timedelta(days=120)
        )

        self.status(
            self.start + timedelta(days=100)
        )

        result = self.status(
            self.start + timedelta(days=99)
        )

        self.assertEqual(
            result["status"], CLOCK_ROLLBACK
        )

        self.assertFalse(result["premium_access"])

    def test_damaged_license(self):
        self.issue(
            self.start + timedelta(days=120)
        )

        with closing(
            sqlite3.connect(self.path)
        ) as db, db:

            db.execute("""
                UPDATE licenses
                SET signed_token = 'damaged'
            """)

        result = self.status()

        self.assertEqual(
            result["status"], SUBSCRIPTION_ERROR
        )

        self.assertFalse(result["premium_access"])
        self.assertTrue(result["error"])

    def test_future_license(self):
        self.issue(
            self.start + timedelta(days=120),
            issued=self.start + timedelta(days=10),
        )

        result = self.status()

        self.assertEqual(
            result["status"], CLOCK_ROLLBACK
        )

        self.assertFalse(result["premium_access"])
        self.assertIsNone(result["paid_expires_at"])

    def test_missing_database(self):
        missing = self.path.with_name("missing.db")

        result = check_subscription_status(
            missing,
            public_key=self.public,
            now=self.now,
        )

        self.assertEqual(
            result["status"], SUBSCRIPTION_ERROR
        )

        self.assertFalse(result["premium_access"])
        self.assertFalse(missing.exists())

    def test_request_updates_last_seen(self):
        self.request(self.now)

        state = load_profile(self.path)

        self.assertEqual(
            state["trial"]["last_seen_at"],
            self.now.isoformat()
        )

    def test_request_rejects_clock_rollback(self):
        later = self.now + timedelta(days=1)

        check_trial_status(
            self.path,
            now=later
        )

        with self.assertRaises(RequestDataError):
            self.request(self.now)

        self.assertEqual(
            list_activation_requests(self.path),
            []
        )

    def test_activation_updates_last_seen(self):
        request = self.request(self.now)

        later = self.now + timedelta(days=1)

        token = self.make_token(
            request,
            self.now,
            self.now + timedelta(days=365)
        )

        activate_license(
            token,
            self.path,
            public_key=self.public,
            now=later
        )

        state = load_profile(self.path)

        self.assertEqual(
            state["trial"]["last_seen_at"],
            later.isoformat()
        )

    def test_activation_rejects_clock_rollback(self):
        request = self.request(self.now)

        token = self.make_token(
            request,
            self.now,
            self.now + timedelta(days=365)
        )

        later = self.now + timedelta(days=1)

        check_trial_status(
            self.path,
            now=later
        )

        with self.assertRaises(LicenseActivationError):
            activate_license(
                token,
                self.path,
                public_key=self.public,
                now=self.now
            )

        self.assertEqual(
            list_licenses(
                self.path,
                public_key=self.public
            ),
            []
        )


if __name__ == "__main__":
    unittest.main()