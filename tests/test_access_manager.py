import unittest

from unittest.mock import patch

from licensing.access_manager import (
    EXTENDED_ANALYTICS,
    DELIVERY_OPTIONS,
    COMMISSION_FORMULA,
    check_feature_access,
)

from licensing.subscription_manager import (
    TRIAL_ACTIVE,
    PAID_ACTIVE,
    FREE,
    CLOCK_ROLLBACK,
    SUBSCRIPTION_ERROR,
)


class AccessManagerTests(unittest.TestCase):

    def setUp(self):
        patcher = patch(
            "licensing.access_manager."
            "check_subscription_status"
        )

        self.subscription = patcher.start()
        self.addCleanup(patcher.stop)

    def check_access(self, status, premium_access):
        self.subscription.return_value = {
            "status": status,
            "premium_access": premium_access,
        }

        return check_feature_access(
            EXTENDED_ANALYTICS
        )

    def test_active_trial(self):
        result = self.check_access(
            TRIAL_ACTIVE, True
        )

        self.assertTrue(result["allowed"])
        self.assertEqual(
            result["reason"], "allowed"
        )

    def test_active_paid(self):
        result = self.check_access(
            PAID_ACTIVE, True
        )

        self.assertTrue(result["allowed"])
        self.assertEqual(
            result["reason"], "allowed"
        )

    def test_free_version(self):
        result = self.check_access(
            FREE, False
        )

        self.assertFalse(result["allowed"])
        self.assertEqual(
            result["reason"],
            "subscription_required"
        )

    def test_clock_rollback(self):
        result = self.check_access(
            CLOCK_ROLLBACK, False
        )

        self.assertFalse(result["allowed"])
        self.assertEqual(
            result["reason"],
            "clock_rollback"
        )

    def test_subscription_error(self):
        result = self.check_access(
            SUBSCRIPTION_ERROR, False
        )

        self.assertFalse(result["allowed"])
        self.assertEqual(
            result["reason"],
            "subscription_error"
        )

    def test_all_premium_features_allowed(self):
        for status in (TRIAL_ACTIVE, PAID_ACTIVE):
            self.subscription.return_value = {
                "status": status,
                "premium_access": True,
            }

            for feature in (
                EXTENDED_ANALYTICS,
                DELIVERY_OPTIONS,
                COMMISSION_FORMULA,
            ):
                with self.subTest(
                    status=status,
                    feature=feature
                ):
                    result = check_feature_access(feature)

                    self.assertTrue(result["allowed"])
                    self.assertEqual(
                        result["feature"], feature
                    )
                    self.assertEqual(
                        result["reason"], "allowed"
                    )

    def test_all_premium_features_denied(self):
        for status, reason in (
            (FREE, "subscription_required"),
            (CLOCK_ROLLBACK, "clock_rollback"),
            (SUBSCRIPTION_ERROR, "subscription_error"),
        ):
            self.subscription.return_value = {
                "status": status,
                "premium_access": False,
            }

            for feature in (
                EXTENDED_ANALYTICS,
                DELIVERY_OPTIONS,
                COMMISSION_FORMULA,
            ):
                with self.subTest(
                    status=status,
                    feature=feature
                ):
                    result = check_feature_access(feature)

                    self.assertFalse(result["allowed"])
                    self.assertEqual(
                        result["feature"], feature
                    )
                    self.assertEqual(
                        result["reason"], reason
                    )

    def test_unknown_feature(self):
        with self.assertRaises(ValueError):
            check_feature_access(
                "unknown_feature"
            )

        self.subscription.assert_not_called()

    def test_inconsistent_status(self):
        for status, access in (
            (TRIAL_ACTIVE, False),
            (PAID_ACTIVE, False),
            (FREE, True),
            (CLOCK_ROLLBACK, True),
            (SUBSCRIPTION_ERROR, True),
            ("UNKNOWN_STATUS", True),
        ):
            with self.subTest(status=status):
                result = self.check_access(
                    status, access
                )

                self.assertFalse(
                    result["allowed"]
                )

    def test_access_is_rechecked(self):
        first = self.check_access(
            PAID_ACTIVE, True
        )

        second = self.check_access(
            FREE, False
        )

        self.assertTrue(first["allowed"])
        self.assertFalse(second["allowed"])

        self.assertEqual(
            self.subscription.call_count, 2
        )


if __name__ == "__main__":
    unittest.main()