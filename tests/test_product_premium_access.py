import os
import tempfile
import unittest

from pathlib import Path
from contextlib import closing
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from database import database
from ui.product_card import ProductCard

from licensing.subscription_manager import (
    TRIAL_ACTIVE,
    PAID_ACTIVE,
    FREE,
    CLOCK_ROLLBACK,
    SUBSCRIPTION_ERROR,
)


class ProductPremiumAccessTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.app = (
            QApplication.instance()
            or QApplication([])
        )

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)

        self.root = Path(temp.name)
        self.db_path = self.root / "test.db"

        self.enterContext(
            patch(
                "database.database.DB_PATH",
                self.db_path
            )
        )

        self.enterContext(
            patch(
                "ui.product_card.IMAGE_DIR",
                self.root / "images"
            )
        )

        database.initialize_database()

        self.settings = QSettings(
            str(self.root / "settings.ini"),
            QSettings.Format.IniFormat
        )

        self.settings.setFallbacksEnabled(False)

        self.settings.setValue(
            "new_product/default_delivery_id", 1
        )

        self.settings.setValue(
            "new_product/default_commission_type",
            "formula"
        )

        self.settings.sync()

        self.enterContext(
            patch(
                "ui.product_card.QSettings",
                return_value=self.settings
            )
        )

        self.subscription = self.enterContext(
            patch(
                "licensing.access_manager."
                "check_subscription_status"
            )
        )

        for method in (
            "information",
            "warning",
            "critical",
        ):
            self.enterContext(
                patch(
                    f"ui.product_card.QMessageBox.{method}"
                )
            )

        self.set_status(PAID_ACTIVE)

        with closing(database.get_connection()) as connection:
            connection.executescript("""
                INSERT INTO delivery_options (
                    id,
                    name,
                    shipping_cost,
                    packaging_cost
                )
                VALUES (1, 'Test delivery', 750, 150);

                INSERT INTO products (
                    id,
                    name,
                    default_buyer_shipping,
                    default_packaging,
                    default_delivery_option_id,
                    default_commission_type,
                    default_commission_value,
                    created_at
                )
                VALUES (
                    1,
                    'Test product',
                    300,
                    50,
                    1,
                    'formula',
                    0,
                    '2026-01-01'
                );

                INSERT INTO products (
                    id,
                    name,
                    default_buyer_shipping,
                    default_packaging,
                    default_commission_type,
                    default_commission_value,
                    created_at
                )
                VALUES (
                    2,
                    'Percent product',
                    300,
                    50,
                    'percent',
                    8,
                    '2026-01-01'
                );
            """)

            connection.commit()

    def set_status(self, status):
        self.subscription.return_value = {
            "status": status,
            "premium_access": status in (
                TRIAL_ACTIVE,
                PAID_ACTIVE
            ),
        }

    def create_card(self, product_id=None):
        card = ProductCard(product_id)

        self.addCleanup(card.deleteLater)
        self.addCleanup(card.close)

        return card

    def formula_enabled(self, card):
        index = card.commission_type.findData(
            "formula"
        )

        return (
            card.commission_type.model()
            .item(index)
            .isEnabled()
        )

    def product_settings(self, product_id):
        with closing(database.get_connection()) as connection:
            return connection.execute(
                """
                SELECT
                    default_delivery_option_id,
                    default_commission_type,
                    default_commission_value,
                    default_buyer_shipping,
                    default_packaging
                FROM products
                WHERE id = ?
                """,
                (product_id,)
            ).fetchone()

    def test_active_subscription_defaults(self):
        for status in (
            TRIAL_ACTIVE,
            PAID_ACTIVE
        ):
            with self.subTest(status=status):
                self.set_status(status)

                card = self.create_card()

                self.assertEqual(
                    card.delivery_option.currentData(),
                    1
                )

                self.assertEqual(
                    card.commission_type.currentData(),
                    "formula"
                )

                self.assertTrue(
                    card.delivery_option.isEnabled()
                )

                self.assertTrue(
                    self.formula_enabled(card)
                )

    def test_restricted_subscription_defaults(self):
        for status in (
            FREE,
            CLOCK_ROLLBACK,
            SUBSCRIPTION_ERROR
        ):
            with self.subTest(status=status):
                self.set_status(status)

                card = self.create_card()

                self.assertIsNone(
                    card.delivery_option.currentData()
                )

                self.assertEqual(
                    card.commission_type.currentData(),
                    "percent"
                )

                self.assertEqual(
                    card.commission_value.value(),
                    0
                )

                self.assertFalse(
                    card.delivery_option.isEnabled()
                )

                self.assertFalse(
                    self.formula_enabled(card)
                )

                # Global defaults must remain unchanged.
                self.assertEqual(
                    int(self.settings.value(
                        "new_product/default_delivery_id"
                    )),
                    1
                )

                self.assertEqual(
                    self.settings.value(
                        "new_product/default_commission_type"
                    ),
                    "formula"
                )

    def test_existing_product_settings_preserved(self):
        self.set_status(FREE)

        card = self.create_card(1)

        self.assertEqual(
            card.delivery_option.currentData(),
            1
        )

        self.assertEqual(
            card.commission_type.currentData(),
            "formula"
        )

        self.assertFalse(
            card.delivery_option.isEnabled()
        )

        self.assertFalse(
            self.formula_enabled(card)
        )

        self.assertTrue(
            card.buyer_shipping.isEnabled()
        )

        self.assertTrue(
            card.packaging.isEnabled()
        )

        card.name.setText("Updated product")
        card.description.setPlainText("Updated description")

        self.assertTrue(card.save())

        self.assertEqual(
            self.product_settings(1),
            (1, "formula", 0, 300, 50)
        )

    def test_subscription_restored(self):
        self.set_status(FREE)

        card = self.create_card(1)

        self.assertFalse(
            card.delivery_option.isEnabled()
        )

        self.assertFalse(
            self.formula_enabled(card)
        )

        self.set_status(PAID_ACTIVE)

        card.refresh_premium_access()

        self.assertTrue(
            card.delivery_option.isEnabled()
        )

        self.assertTrue(
            self.formula_enabled(card)
        )

        self.assertEqual(
            card.delivery_option.currentData(),
            1
        )

        self.assertEqual(
            card.commission_type.currentData(),
            "formula"
        )

    def test_intentional_commission_change(self):
        self.set_status(FREE)

        card = self.create_card(1)

        index = card.commission_type.findData(
            "percent"
        )

        card.commission_type.setCurrentIndex(index)
        card.commission_value.setValue(7)

        self.assertTrue(card.save())

        self.assertEqual(
            self.product_settings(1),
            (1, "percent", 7, 300, 50)
        )

        self.set_status(PAID_ACTIVE)

        card.refresh_premium_access()

        reopened = self.create_card(1)

        self.assertEqual(
            reopened.commission_type.currentData(),
            "percent"
        )

        self.assertEqual(
            reopened.commission_value.value(),
            7
        )

    def test_new_product_without_subscription(self):
        self.set_status(FREE)

        card = self.create_card()

        card.name.setText("New free product")
        card.buyer_shipping.setValue(300)
        card.packaging.setValue(50)
        card.commission_value.setValue(8)

        self.assertTrue(card.save())

        self.assertEqual(
            self.product_settings(card.product_id),
            (None, "percent", 8, 300, 50)
        )

    def test_subscription_expires_before_new_product_save(self):
        card = self.create_card()

        card.name.setText("Pending product")
        card.buyer_shipping.setValue(300)
        card.packaging.setValue(50)

        self.set_status(FREE)

        self.assertFalse(card.save())

        self.assertIsNone(card.product_id)

        self.assertIsNone(
            card.delivery_option.currentData()
        )

        self.assertEqual(
            card.commission_type.currentData(),
            "percent"
        )

        self.assertEqual(
            card.commission_value.value(),
            0
        )

        self.assertTrue(card.save())

        self.assertEqual(
            self.product_settings(card.product_id),
            (None, "percent", 0, 300, 50)
        )

    def test_subscription_expires_before_existing_product_save(self):
        card = self.create_card(2)

        card.select_delivery_option(1)

        index = card.commission_type.findData(
            "formula"
        )

        card.commission_type.setCurrentIndex(index)

        self.set_status(FREE)

        self.assertFalse(card.save())

        self.assertEqual(
            self.product_settings(2),
            (None, "percent", 8, 300, 50)
        )

        self.assertIsNone(
            card.delivery_option.currentData()
        )

        self.assertEqual(
            card.commission_type.currentData(),
            "percent"
        )

        self.assertEqual(
            card.commission_value.value(),
            8
        )

        self.assertTrue(card.save())

    def test_delivery_options_refresh(self):
        card = self.create_card(1)

        with closing(database.get_connection()) as connection:
            connection.execute(
                """
                INSERT INTO delivery_options (
                    id,
                    name,
                    shipping_cost,
                    packaging_cost
                )
                VALUES (2, 'Second delivery', 500, 100)
                """
            )

            connection.commit()

        card.load_delivery_options()
        card.load_delivery_options()

        self.assertEqual(
            card.delivery_option.count(),
            3
        )

        self.assertGreaterEqual(
            card.delivery_option.findData(2),
            0
        )

        self.assertEqual(
            card.delivery_option.currentData(),
            1
        )

        self.assertEqual(
            card.buyer_shipping.value(),
            300
        )

        self.assertEqual(
            card.packaging.value(),
            50
        )

    def test_deleted_delivery_option_preserved(self):
        card = self.create_card(1)

        with closing(database.get_connection()) as connection:
            connection.execute(
                "DELETE FROM delivery_options WHERE id = 1"
            )

            connection.commit()

        card.load_delivery_options()

        self.assertEqual(
            card.delivery_option.currentData(),
            1
        )

        index = card.delivery_option.currentIndex()

        self.assertFalse(
            card.delivery_option.model()
            .item(index)
            .isEnabled()
        )

        self.set_status(FREE)

        card.refresh_premium_access()
        card.name.setText("Updated product")

        self.assertTrue(card.save())

        self.assertEqual(
            self.product_settings(1),
            (1, "formula", 0, 300, 50)
        )


if __name__ == "__main__":
    unittest.main()