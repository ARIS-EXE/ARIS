import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from licensing.profile_manager import create_profile
from licensing.license_format import decode_request
from licensing.request_manager import (
    RequestDataError,
    create_activation_request,
    list_activation_requests,
)


class RequestManagerTests(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

        self.path = Path(self.temp.name) / "profile.db"

        create_profile(
            " User@example.com ",
            self.path
        )

    def test_empty_history(self):
        self.assertEqual(
            list_activation_requests(self.path),
            []
        )

    def test_purchase(self):
        item = create_activation_request(
            "purchase", 3, self.path
        )

        self.assertEqual(
            item["email"],
            "user@example.com"
        )

        self.assertEqual(
            item["requested_months"],
            3
        )

        self.assertEqual(
            decode_request(item["token"]),
            {
                k: v
                for k, v in item.items()
                if k != "token"
            }
        )

        self.assertEqual(
            list_activation_requests(self.path),
            [item]
        )

    def test_renewal_and_order(self):
        first = create_activation_request(
            "purchase", 6, self.path,
            now=datetime(
                2028, 1, 1,
                tzinfo=timezone.utc
            )
        )

        second = create_activation_request(
            "renewal", 12, self.path,
            now=datetime(
                2028, 2, 1,
                tzinfo=timezone.utc
            )
        )

        self.assertNotEqual(
            first["request_id"],
            second["request_id"]
        )

        self.assertEqual(
            list_activation_requests(self.path),
            [second, first]
        )

    def test_invalid_request_not_saved(self):
        for kind, months in [
            ("special", 12),
            ("purchase", 1),
            ("purchase", True),
        ]:
            with self.subTest(
                kind=kind,
                months=months
            ):
                with self.assertRaises(ValueError):
                    create_activation_request(
                        kind, months, self.path
                    )

        self.assertEqual(
            list_activation_requests(self.path),
            []
        )

    def test_missing_database(self):
        missing = self.path.with_name("missing.db")

        with self.assertRaises(FileNotFoundError):
            create_activation_request(
                "purchase", 12, missing
            )

        with self.assertRaises(FileNotFoundError):
            list_activation_requests(missing)

        self.assertFalse(missing.exists())

    def test_damaged_record(self):
        create_activation_request(
            "purchase", 12, self.path
        )

        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(
                "UPDATE activation_requests "
                "SET protected_data = ?",
                (b"bad",)
            )

        with self.assertRaises(RequestDataError):
            list_activation_requests(self.path)

        with self.assertRaises(RequestDataError):
            create_activation_request(
                "renewal", 12, self.path
            )

    def test_request_id_mismatch(self):
        create_activation_request(
            "purchase", 12, self.path
        )

        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(
                "UPDATE activation_requests "
                "SET request_id = 'changed'"
            )

        with self.assertRaises(RequestDataError):
            list_activation_requests(self.path)


if __name__ == "__main__":
    unittest.main()