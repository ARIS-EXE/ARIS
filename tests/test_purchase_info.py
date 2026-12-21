import unittest

from licensing.license_format import create_request, encode_request, decode_request, REQUESTED_MONTHS
from licensing.purchase_info import (
    SUBSCRIPTION_PRICES, get_subscription_price, format_price,
    subscription_plan_label, get_payment_id,
)


class PurchaseInfoTests(unittest.TestCase):
    def test_prices_match_supported_periods(self):
        self.assertEqual(set(SUBSCRIPTION_PRICES), REQUESTED_MONTHS)
        for months, price in ((3, 490), (6, 890), (12, 1490)):
            with self.subTest(months=months):
                self.assertEqual(get_subscription_price(months), price)

    def test_invalid_periods_rejected(self):
        for value in (0, 1, 4, 24, '3', 3.0, True, None):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    get_subscription_price(value)

    def test_price_labels(self):
        self.assertEqual(format_price(1490), '1 490 ₽')
        self.assertEqual(subscription_plan_label(3), '3 месяца — 490 ₽')
        self.assertEqual(subscription_plan_label(6), '6 месяцев — 890 ₽')
        self.assertEqual(subscription_plan_label(12), '12 месяцев — 1 490 ₽')

    def test_payment_id_known_example(self):
        self.assertEqual(get_payment_id('8f2c91d4-b7a2-49e3-812a-3697a2b104c6'), 'ARIS-8F2C91D4B7A2')

    def test_payment_id_stable_after_request_encoding(self):
        request = create_request('test@example.com', 'purchase', 6)
        restored = decode_request(encode_request(request))
        self.assertEqual(get_payment_id(restored['request_id']), get_payment_id(request['request_id']))
        self.assertRegex(get_payment_id(restored['request_id']), r'^ARIS-[0-9A-F]{12}$')

    def test_distinct_example_requests(self):
        self.assertNotEqual(
            get_payment_id('8f2c91d4-b7a2-49e3-812a-3697a2b104c6'),
            get_payment_id('c729f18a-320d-49e3-812a-3697a2b104c6'),
        )

    def test_invalid_payment_id_rejected(self):
        for value in ('invalid', '', '00000000-0000-0000-0000-000000000000'):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    get_payment_id(value)


if __name__ == '__main__':
    unittest.main()
