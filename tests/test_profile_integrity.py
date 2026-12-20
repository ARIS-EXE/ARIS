import sqlite3
import tempfile
import unittest

from contextlib import closing
from pathlib import Path

from licensing.profile_manager import (
    create_profile,
    load_profile,
    ProfileDataError,
)

from licensing.security import (
    protect_data,
    unprotect_data,
    ProtectedDataError,
    _cipher,
)


class ProfileIntegrityTests(unittest.TestCase):

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)

        self.path = Path(temp.name) / "profile.db"

        self.state = create_profile(
            "user@example.com",
            self.path
        )

    def replace_record(self, purpose, data):
        sql = {
            "profile": (
                "UPDATE profile SET protected_data = ? "
                "WHERE id = 1"
            ),
            "trial": (
                "UPDATE trial SET protected_data = ? "
                "WHERE profile_id = 1"
            ),
        }[purpose]

        with closing(
            sqlite3.connect(self.path)
        ) as db, db:

            db.execute(
                sql,
                (protect_data(data, purpose),)
            )

    def assert_invalid_json(self, raw):
        token = _cipher.encrypt(
            raw.encode("utf-8")
        )

        with self.assertRaises(ProtectedDataError):
            unprotect_data(token, "profile")

    def test_valid_profile(self):
        self.assertEqual(
            load_profile(self.path),
            self.state
        )

    def test_wrong_schema_version(self):
        for version in (0, 2):

            with self.subTest(version=version):

                with closing(
                    sqlite3.connect(self.path)
                ) as db, db:

                    db.execute(
                        f"PRAGMA user_version = {version}"
                    )

                with self.assertRaises(ProfileDataError):
                    load_profile(self.path)

    def test_invalid_profile_fields(self):
        original = self.state["profile"]

        for data in (
            {**original, "extra": True},
            {
                k: v for k, v in original.items()
                if k != "email"
            },
        ):
            self.replace_record("profile", data)

            with self.assertRaises(ProfileDataError):
                load_profile(self.path)

    def test_invalid_trial_fields(self):
        original = self.state["trial"]

        for data in (
            {**original, "extra": True},
            {
                k: v for k, v in original.items()
                if k != "expires_at"
            },
        ):
            self.replace_record("trial", data)

            with self.assertRaises(ProfileDataError):
                load_profile(self.path)

    def test_valid_envelope(self):
        data = {"email": "user@example.com"}

        token = protect_data(data, "profile")

        self.assertEqual(
            unprotect_data(token, "profile"),
            data
        )

    def test_invalid_envelope_version(self):
        for version in (
            "true", "1.0", "2", '"1"'
        ):
            with self.subTest(version=version):
                self.assert_invalid_json(
                    '{"version":' + version
                    + ',"purpose":"profile","data":{}}'
                )

    def test_extra_envelope_field(self):
        self.assert_invalid_json(
            '{"version":1,"purpose":"profile",'
            '"data":{},"extra":0}'
        )

    def test_duplicate_json_fields(self):
        for raw in (
            '{"version":1,"version":1,'
            '"purpose":"profile","data":{}}',

            '{"version":1,"purpose":"profile",'
            '"data":{"email":"a","email":"b"}}',
        ):
            self.assert_invalid_json(raw)

    def test_invalid_json_constants(self):
        for value in (
            "NaN", "Infinity", "-Infinity"
        ):
            self.assert_invalid_json(
                '{"version":1,"purpose":"profile",'
                '"data":{"x":' + value + '}}'
            )


if __name__ == "__main__":
    unittest.main()