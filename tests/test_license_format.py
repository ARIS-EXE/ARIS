import base64
import json
import unittest
import uuid
from datetime import datetime, timedelta, timezone

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from licensing import license_format as lf


def b64(raw):
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


class LicenseFormatTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)
        self.request = lf.create_request(" User@Example.COM ", "purchase", now=self.now)
        self.license = {
            "format_version": 1,
            "license_id": str(uuid.uuid4()),
            "request_id": self.request["request_id"],
            "email": self.request["email"],
            "issued_at": self.now.isoformat(),
            "expires_at": self.now.replace(year=2027).isoformat(),
            "product": "ARIS",
        }
        # Temporary in-memory test key, never saved.
        self.private = Ed25519PrivateKey.generate()
        self.public = self.private.public_key()

    def sign(self, payload=None):
        message = lf.license_signing_message(self.license if payload is None else payload)
        return message.decode("ascii") + "." + b64(self.private.sign(message))

    def test_request_round_trip(self):
        token = lf.encode_request(self.request)
        self.assertTrue(token.startswith(lf.REQUEST_PREFIX))
        self.assertEqual(lf.decode_request("\n" + token + " "), self.request)
        self.assertEqual(self.request["email"], "user@example.com")
        self.assertEqual(self.request["requested_months"], 12)

    def test_request_types_and_terms(self):
        for kind in ("purchase", "renewal"):
            for months in (3, 6, 12):
                with self.subTest(kind=kind, months=months):
                    request = lf.create_request("a@b.example", kind, months)
                    self.assertEqual(lf.decode_request(lf.encode_request(request)), request)

    def test_unique_request_ids(self):
        other = lf.create_request("user@example.com", "purchase", now=self.now)
        self.assertNotEqual(other["request_id"], self.request["request_id"])

    def test_timezone_normalization(self):
        local = self.now.astimezone(timezone(timedelta(hours=9)))
        self.assertEqual(lf.create_request("a@b.example", "purchase", now=local)["created_at"], self.now.isoformat())
        with self.assertRaises(lf.LicenseFormatError):
            lf.create_request("a@b.example", "purchase", now=self.now.replace(tzinfo=None))

    def test_bad_request_fields(self):
        for field, value in (("format_version", True), ("format_version", 2),
                             ("request_id", str(uuid.uuid1())), ("request_id", "abc"),
                             ("email", "USER@example.com"), ("email", "invalid"),
                             ("request_type", "special"), ("request_type", []),
                             ("requested_months", 1), ("requested_months", 12.0),
                             ("requested_months", True), ("created_at", "2026-12-15"),
                             ("created_at", "2026-02-30T12:00:00+00:00")):
            with self.subTest(field=field, value=value):
                with self.assertRaises(lf.LicenseFormatError):
                    lf.encode_request(dict(self.request, **{field: value}))
        for altered in (dict(self.request, extra=1), {k:v for k,v in self.request.items() if k != "email"}):
            with self.assertRaises(lf.LicenseFormatError):
                lf.encode_request(altered)

    def test_bad_request_encoding(self):
        for token in ("ARIS-REQ-2.abc", lf.REQUEST_PREFIX + "a=", lf.REQUEST_PREFIX + "a!",
                      lf.REQUEST_PREFIX + b64(b"not json"), lf.REQUEST_PREFIX + "A" * 8192,
                      lf.REQUEST_PREFIX + b64(b'{"email":"a","email":"b"}'),
                      lf.REQUEST_PREFIX + b64(b'{"email":NaN}'),
                      lf.REQUEST_PREFIX + b64(b'\xff')):
            with self.subTest(token=token[:60]):
                with self.assertRaises(lf.LicenseFormatError):
                    lf.decode_request(token)

    def test_license_round_trip(self):
        self.assertEqual(lf.verify_license(self.sign(), self.public), self.license)

    def test_license_wrong_key(self):
        with self.assertRaises(lf.LicenseFormatError):
            lf.verify_license(self.sign(), Ed25519PrivateKey.generate().public_key())

    def test_tampered_payload(self):
        token = self.sign()
        message = lf.license_signing_message(dict(self.license, expires_at="2028-12-15T12:00:00+00:00"))
        with self.assertRaises(lf.LicenseFormatError):
            lf.verify_license(message.decode("ascii") + "." + token.rsplit(".", 1)[1], self.public)

    def test_tampered_signature(self):
        token = self.sign()
        message, signature = token.rsplit(".", 1)
        changed = ("A" if signature[0] != "A" else "B") + signature[1:]
        with self.assertRaises(lf.LicenseFormatError):
            lf.verify_license(message + "." + changed, self.public)

    def test_bad_license_fields_even_with_valid_signature(self):
        for field, value in (("product", "OTHER"), ("format_version", True),
                             ("license_id", "bad"), ("expires_at", self.license["issued_at"]),
                             ("expires_at", "2025-12-15T12:00:00+00:00"),
                             ("email", "USER@example.com")):
            with self.subTest(field=field, value=value):
                payload = dict(self.license, **{field: value})
                message = (lf.LICENSE_PREFIX + b64(json.dumps(payload).encode())).encode("ascii")
                token = message.decode("ascii") + "." + b64(self.private.sign(message))
                with self.assertRaises(lf.LicenseFormatError):
                    lf.verify_license(token, self.public)

    def test_invalid_license_encoding(self):
        for token in (lf.encode_request(self.request), lf.LICENSE_PREFIX + "abc", self.sign() + ".abc",
                      lf.LICENSE_PREFIX + "abc.AA", lf.LICENSE_PREFIX + "é." + b64(b"x" * 64)):
            with self.subTest(token=token[:60]):
                with self.assertRaises(lf.LicenseFormatError):
                    lf.verify_license(token, self.public)

    def test_expiration_is_not_activation_check(self):
        historical = dict(self.license, issued_at="2000-01-01T00:00:00+00:00", expires_at="2001-01-01T00:00:00+00:00")
        self.assertEqual(lf.verify_license(self.sign(historical), self.public), historical)


if __name__ == "__main__":
    unittest.main(verbosity=2)
