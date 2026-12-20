import os
import sqlite3
import tempfile
import unittest

from pathlib import Path
from contextlib import closing
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from ui.sale_card import SaleCard

from licensing.subscription_manager import (
    TRIAL_ACTIVE,
    PAID_ACTIVE,
    FREE,
    CLOCK_ROLLBACK,
    SUBSCRIPTION_ERROR,
)


class SalePremiumAccessTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.app = (
            QApplication.instance()
            or QApplication([])
        )

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)

        self.db_path = Path(temp.name) / "test.db"

        with closing(self.get_connection()) as connection:
            connection.executescript("""
                CREATE TABLE products (
                    id INTEGER PRIMARY KEY,
                    manufacturer_price INTEGER
                );

                CREATE TABLE delivery_options (
                    id INTEGER PRIMARY KEY,
                    shipping_cost INTEGER,
                    packaging_cost INTEGER
                );

                CREATE TABLE app_settings (
                    key TEXT PRIMARY KEY,
                    value TEXT
                );

                INSERT INTO products
                VALUES (1, 10000);

                INSERT INTO delivery_options
                VALUES (1, 750, 150);

                INSERT INTO delivery_options
                VALUES (2, 0, 0);

                INSERT INTO app_settings
                VALUES (
                    'commission_formula',
                    'sale_price * 0.1 + buyer_shipping + packaging'
                );
            """)

            connection.commit()

        self.enterContext(
            patch(
                "database.database.get_connection",
                side_effect=self.get_connection
            )
        )

        self.enterContext(
            patch(
                "ui.sale_card.get_connection",
                side_effect=self.get_connection
            )
        )

        self.subscription = self.enterContext(
            patch(
                "licensing.access_manager."
                "check_subscription_status"
            )
        )

        self.enterContext(
            patch.object(
                SaleCard,
                "show_instance_image"
            )
        )

        self.set_status(PAID_ACTIVE)

        self.card = SaleCard()

        self.addCleanup(self.card.deleteLater)
        self.addCleanup(self.card.close)

    def get_connection(self):
        return sqlite3.connect(self.db_path)

    def set_status(self, status):
        self.subscription.return_value = {
            "status": status,
            "premium_access": status in (
                TRIAL_ACTIVE,
                PAID_ACTIVE
            ),
        }

    def add_item(
        self,
        instance_id=1,
        delivery_id=1,
        commission_type="formula",
        commission_value=0
    ):
        self.card.select_instance(
            instance_id,
            1,
            instance_id,
            "Test manufacturer",
            "TEST-001",
            "Test product",
            "",
            4000,
            500,
            300,
            50,
            delivery_id,
            commission_type,
            commission_value
        )

        row = self.card.items_table.rowCount() - 1

        self.widget(row, 7).setValue(10000)

        return row

    def widget(self, row, column):
        return self.card.items_table.cellWidget(
            row, column
        )

    def expenses(self, row):
        return tuple(
            self.widget(row, column).value()
            for column in (8, 9, 10)
        )

    def warning_visible(self):
        return not (
            self.card.premium_expenses_hint.isHidden()
        )

    def test_trial_and_paid_access(self):
        for number, status in enumerate(
            (TRIAL_ACTIVE, PAID_ACTIVE),
            start=1
        ):
            with self.subTest(status=status):
                self.set_status(status)

                row = self.add_item(
                    instance_id=number
                )

                self.assertEqual(
                    self.expenses(row),
                    (750, 150, 1900)
                )

                self.assertFalse(
                    self.warning_visible()
                )

    def test_restricted_modes(self):
        for number, status in enumerate(
            (FREE, CLOCK_ROLLBACK, SUBSCRIPTION_ERROR),
            start=1
        ):
            with self.subTest(status=status):
                self.set_status(status)

                row = self.add_item(
                    instance_id=number
                )

                self.assertEqual(
                    self.expenses(row),
                    (300, 50, 0)
                )

                self.assertTrue(
                    self.warning_visible()
                )

    def test_free_commission_types(self):
        self.set_status(FREE)

        percent_row = self.add_item(
            instance_id=1,
            delivery_id=None,
            commission_type="percent",
            commission_value=8
        )

        fixed_row = self.add_item(
            instance_id=2,
            delivery_id=None,
            commission_type="fixed",
            commission_value=600
        )

        self.assertEqual(
            self.expenses(percent_row),
            (300, 50, 800)
        )

        self.assertEqual(
            self.expenses(fixed_row),
            (300, 50, 600)
        )

        self.assertFalse(
            self.warning_visible()
        )

    def test_subscription_transition(self):
        row = self.add_item()

        self.assertEqual(
            self.expenses(row),
            (750, 150, 1900)
        )

        self.set_status(FREE)

        # Existing expenses remain unchanged.
        self.assertEqual(
            self.expenses(row),
            (750, 150, 1900)
        )

        self.widget(row, 7).setValue(12000)

        self.assertEqual(
            self.expenses(row),
            (750, 150, 0)
        )

        self.assertTrue(
            self.warning_visible()
        )

        self.set_status(PAID_ACTIVE)

        self.widget(row, 7).setValue(15000)

        self.assertEqual(
            self.expenses(row),
            (750, 150, 2400)
        )

        self.assertFalse(
            self.warning_visible()
        )

    def test_formula_and_manual_commission(self):
        row = self.add_item()

        commission = self.widget(row, 10)

        # Leaving the field without editing.
        commission.editingFinished.emit()

        self.widget(row, 7).setValue(12000)
        self.assertEqual(commission.value(), 2100)

        self.widget(row, 8).setValue(500)
        self.assertEqual(commission.value(), 1850)

        self.widget(row, 9).setValue(200)
        self.assertEqual(commission.value(), 1900)

        # Manual commission.
        commission.setValue(700)

        self.widget(row, 7).setValue(15000)
        self.widget(row, 8).setValue(800)
        self.widget(row, 9).setValue(300)

        self.assertEqual(commission.value(), 700)

        self.set_status(FREE)

        self.widget(row, 7).setValue(16000)

        self.assertEqual(commission.value(), 700)

    def test_warning_removed_with_item(self):
        self.set_status(FREE)

        self.add_item(instance_id=1)

        self.add_item(
            instance_id=2,
            delivery_id=None,
            commission_type="percent",
            commission_value=8
        )

        self.assertTrue(
            self.warning_visible()
        )

        # Remove the restricted item.
        self.card.remove_table_row(0)

        self.assertFalse(
            self.warning_visible()
        )

        self.add_item(instance_id=3)

        self.assertTrue(
            self.warning_visible()
        )

        # Remove all remaining items.
        self.card.remove_table_row(0)
        self.card.remove_table_row(0)

        self.assertEqual(
            self.card.items_table.rowCount(), 0
        )

        self.assertFalse(
            self.warning_visible()
        )

    def test_zero_and_missing_delivery_options(self):
        zero_row = self.add_item(
            instance_id=1,
            delivery_id=2
        )

        self.assertEqual(
            self.expenses(zero_row),
            (0, 0, 1000)
        )

        missing_row = self.add_item(
            instance_id=2,
            delivery_id=999
        )

        self.assertEqual(
            self.expenses(missing_row),
            (300, 50, 1350)
        )

    def test_existing_sale_item_preserved(self):
        self.set_status(FREE)

        self.card.add_existing_item((
            1,          # sale_item_id
            1,          # instance_id
            1,          # product_id
            1,          # internal_number
            "Test",     # manufacturer
            "TEST-001", # part_number
            "Product",  # product_name
            "",         # barcode
            4000,       # purchase_price
            500,        # purchase_shipping
            10000,      # sale_price
            750,        # buyer_shipping
            150,        # packaging
            1900,       # commission
            2700,       # profit
            1           # active
        ))

        self.assertEqual(
            self.expenses(0),
            (750, 150, 1900)
        )

        self.assertEqual(
            self.card.items_table.item(0, 11).text(),
            "2700"
        )

        self.assertFalse(
            self.warning_visible()
        )


if __name__ == "__main__":
    unittest.main()