
import os
import tempfile
import unittest

from pathlib import Path
from contextlib import closing
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QDialog

from database import database
from ui import settings as settings_ui

from licensing.subscription_manager import (
    TRIAL_ACTIVE,
    PAID_ACTIVE,
    FREE,
    CLOCK_ROLLBACK,
    SUBSCRIPTION_ERROR,
)


class SettingsPremiumAccessTests(unittest.TestCase):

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
                "ui.settings.DB_PATH",
                self.db_path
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
                "ui.settings.QSettings",
                return_value=self.settings
            )
        )

        self.subscription = self.enterContext(
            patch(
                "licensing.access_manager."
                "check_subscription_status"
            )
        )

        self.purchase_options = [
            value
            for _, value
            in settings_ui.DISTRIBUTION_OPTIONS
        ]

        self.enterContext(
            patch(
                "ui.settings.get_purchase_distribution_defaults",
                return_value=(
                    self.purchase_options[0],
                    self.purchase_options[0]
                )
            )
        )

        self.save_purchase = self.enterContext(
            patch(
                "ui.settings.save_purchase_distribution_defaults"
            )
        )

        for method in (
            "information",
            "warning",
            "critical"
        ):
            self.enterContext(
                patch(
                    f"ui.settings.QMessageBox.{method}"
                )
            )

        with closing(database.get_connection()) as connection:
            connection.executescript("""
                INSERT INTO delivery_options (
                    id,
                    name,
                    shipping_cost,
                    packaging_cost
                )
                VALUES (1, 'First delivery', 750, 150);

                INSERT INTO delivery_options (
                    id,
                    name,
                    shipping_cost,
                    packaging_cost
                )
                VALUES (2, 'Second delivery', 300, 50);

                INSERT INTO app_settings (
                    key,
                    value
                )
                VALUES (
                    'commission_formula',
                    'sale_price * 0.1'
                );
            """)

            connection.commit()

        self.set_status(PAID_ACTIVE)

    def set_status(self, status):
        self.subscription.return_value = {
            "status": status,
            "premium_access": status in (
                TRIAL_ACTIVE,
                PAID_ACTIVE
            ),
        }

    def create_dialog(self):
        dialog = settings_ui.SettingsDialog()

        self.addCleanup(dialog.deleteLater)
        self.addCleanup(dialog.close)

        return dialog

    def saved_formula(self):
        with closing(database.get_connection()) as connection:
            return connection.execute(
                """
                SELECT value
                FROM app_settings
                WHERE key = 'commission_formula'
                """
            ).fetchone()[0]

    def delivery_options(self):
        with closing(database.get_connection()) as connection:
            return connection.execute(
                """
                SELECT
                    id,
                    name,
                    shipping_cost,
                    packaging_cost
                FROM delivery_options
                ORDER BY id
                """
            ).fetchall()

    def saved_delivery_default(self):
        return int(
            self.settings.value(
                "new_product/default_delivery_id"
            )
        )

    def saved_commission_default(self):
        return self.settings.value(
            "new_product/default_commission_type"
        )

    def formula_enabled(self, dialog):
        index = dialog.default_commission_combo.findData(
            "formula"
        )

        return (
            dialog.default_commission_combo.model()
            .item(index)
            .isEnabled()
        )

    def select_combo_value(self, combo, value):
        index = combo.findData(value)

        self.assertGreaterEqual(index, 0)

        combo.setCurrentIndex(index)

    def assert_premium_controls(self, dialog, allowed):
        for button in dialog.delivery_controls:
            self.assertEqual(
                button.isEnabled(),
                allowed
            )

        for button in dialog.formula_controls:
            self.assertEqual(
                button.isEnabled(),
                allowed
            )

        self.assertEqual(
            dialog.default_delivery_combo.isEnabled(),
            allowed
        )

        self.assertEqual(
            self.formula_enabled(dialog),
            allowed
        )

        self.assertEqual(
            dialog.delivery_access_hint.isHidden(),
            allowed
        )

        self.assertEqual(
            dialog.formula_access_hint.isHidden(),
            allowed
        )

    def mock_input_dialogs(self, expire=False):
        name_dialog = Mock()
        shipping_dialog = Mock()
        packaging_dialog = Mock()

        for dialog in (
            name_dialog,
            shipping_dialog,
            packaging_dialog
        ):
            dialog.exec.return_value = (
                QDialog.DialogCode.Accepted
            )

        name_dialog.textValue.return_value = (
            "New delivery"
        )

        shipping_dialog.intValue.return_value = 500
        packaging_dialog.intValue.return_value = 100

        if expire:
            def finish_dialog():
                self.set_status(FREE)
                return QDialog.DialogCode.Accepted

            packaging_dialog.exec.side_effect = (
                finish_dialog
            )

        return [
            name_dialog,
            shipping_dialog,
            packaging_dialog
        ]

    def confirm_delivery_delete(
        self,
        dialog,
        expire=False
    ):
        message = Mock()

        delete_button = Mock()
        cancel_button = Mock()

        message.addButton.side_effect = [
            delete_button,
            cancel_button
        ]

        message.clickedButton.return_value = (
            delete_button
        )

        if expire:
            def finish_dialog():
                self.set_status(FREE)
                return 0

            message.exec.side_effect = finish_dialog

        with patch(
            "ui.settings.QMessageBox",
            return_value=message
        ):
            dialog.delete_delivery_option()

    def test_active_subscription_controls(self):
        for status in (
            TRIAL_ACTIVE,
            PAID_ACTIVE
        ):
            with self.subTest(status=status):
                self.set_status(status)

                dialog = self.create_dialog()

                self.assert_premium_controls(
                    dialog, True
                )

    def test_restricted_subscription_controls(self):
        for status in (
            FREE,
            CLOCK_ROLLBACK,
            SUBSCRIPTION_ERROR
        ):
            with self.subTest(status=status):
                self.set_status(status)

                dialog = self.create_dialog()

                self.assert_premium_controls(
                    dialog, False
                )

                self.assertEqual(
                    dialog.delivery_table.rowCount(),
                    2
                )

                self.assertEqual(
                    dialog.commission_formula_input.text(),
                    "sale_price * 0.1"
                )

                self.assertEqual(
                    dialog.default_delivery_combo.currentData(),
                    1
                )

                self.assertEqual(
                    dialog.default_commission_combo.currentData(),
                    "formula"
                )

                self.assertEqual(
                    self.saved_delivery_default(),
                    1
                )

                self.assertEqual(
                    self.saved_commission_default(),
                    "formula"
                )

    def test_subscription_transition(self):
        dialog = self.create_dialog()

        self.assert_premium_controls(
            dialog, True
        )

        self.set_status(FREE)

        dialog.pages.setCurrentIndex(2)

        self.assert_premium_controls(
            dialog, False
        )

        self.set_status(PAID_ACTIVE)

        dialog.pages.setCurrentIndex(0)
        dialog.pages.setCurrentIndex(2)

        self.assert_premium_controls(
            dialog, True
        )

        self.assertEqual(
            dialog.commission_formula_input.text(),
            "sale_price * 0.1"
        )

        self.assertEqual(
            self.saved_delivery_default(),
            1
        )

        self.assertEqual(
            self.saved_commission_default(),
            "formula"
        )

    def test_delivery_default_access(self):
        dialog = self.create_dialog()

        self.select_combo_value(
            dialog.default_delivery_combo,
            2
        )

        self.assertEqual(
            self.saved_delivery_default(),
            2
        )

        self.set_status(FREE)

        # Simulate a change before refreshing controls.
        self.select_combo_value(
            dialog.default_delivery_combo,
            1
        )

        self.assertEqual(
            self.saved_delivery_default(),
            2
        )

        self.assertEqual(
            dialog.default_delivery_combo.currentData(),
            2
        )

    def test_free_commission_defaults(self):
        self.set_status(FREE)

        dialog = self.create_dialog()

        for commission_type in (
            "percent",
            "fixed"
        ):
            self.select_combo_value(
                dialog.default_commission_combo,
                commission_type
            )

            self.assertEqual(
                self.saved_commission_default(),
                commission_type
            )

            self.assertEqual(
                self.saved_delivery_default(),
                1
            )

        # Formula must not be assigned without access.
        self.select_combo_value(
            dialog.default_commission_combo,
            "formula"
        )

        self.assertEqual(
            self.saved_commission_default(),
            "fixed"
        )

        self.assertEqual(
            dialog.default_commission_combo.currentData(),
            "fixed"
        )

        self.set_status(PAID_ACTIVE)

        dialog.refresh_premium_access()

        self.assertEqual(
            dialog.default_commission_combo.currentData(),
            "fixed"
        )

    def test_formula_constructor_access(self):
        dialog = self.create_dialog()

        dialog.clear_commission_formula()

        self.assertEqual(
            dialog.commission_formula_input.text(),
            ""
        )

        dialog.insert_formula_text(
            "sale_price * 0.2"
        )

        self.assertEqual(
            dialog.commission_formula_input.text(),
            "sale_price * 0.2"
        )

        self.set_status(FREE)

        dialog.insert_formula_text(" + 100")
        dialog.clear_commission_formula()

        self.assertEqual(
            dialog.commission_formula_input.text(),
            "sale_price * 0.2"
        )

        self.assertEqual(
            self.saved_formula(),
            "sale_price * 0.1"
        )

    def test_formula_save_access(self):
        dialog = self.create_dialog()

        dialog.commission_formula_input.setText(
            "sale_price * 0.2"
        )

        dialog.save_commission_formula()

        self.assertEqual(
            self.saved_formula(),
            "sale_price * 0.2"
        )

        self.set_status(FREE)

        dialog.commission_formula_input.setText(
            "sale_price * 0.3"
        )

        dialog.save_commission_formula()

        self.assertEqual(
            self.saved_formula(),
            "sale_price * 0.2"
        )

    def test_delivery_operations_denied(self):
        self.set_status(FREE)

        dialog = self.create_dialog()

        before = self.delivery_options()

        with patch(
            "ui.settings.QInputDialog"
        ) as input_dialog:
            dialog.add_delivery_option()

            input_dialog.assert_not_called()

        dialog.delivery_table.setCurrentCell(0, 0)

        with patch(
            "ui.settings.QMessageBox"
        ) as message:
            dialog.delete_delivery_option()

            # No confirmation dialog should be created.
            message.assert_not_called()

        self.assertEqual(
            self.delivery_options(),
            before
        )

    def test_paid_delivery_operations(self):
        dialog = self.create_dialog()

        with patch(
            "ui.settings.QInputDialog",
            side_effect=self.mock_input_dialogs()
        ):
            dialog.add_delivery_option()

        self.assertEqual(
            len(self.delivery_options()),
            3
        )

        self.assertEqual(
            self.delivery_options()[-1][1:],
            ("New delivery", 500, 100)
        )

        for row in range(
            dialog.delivery_table.rowCount()
        ):
            item = dialog.delivery_table.item(
                row, 0
            )

            if item.text() == "New delivery":
                dialog.delivery_table.setCurrentCell(
                    row, 0
                )
                break
        else:
            self.fail("New delivery not found")

        self.confirm_delivery_delete(dialog)

        self.assertEqual(
            len(self.delivery_options()),
            2
        )

        self.assertEqual(
            self.saved_delivery_default(),
            1
        )

        self.assertEqual(
            self.saved_commission_default(),
            "formula"
        )

    def test_subscription_expires_during_delivery_add(self):
        dialog = self.create_dialog()

        before = self.delivery_options()

        with patch(
            "ui.settings.QInputDialog",
            side_effect=self.mock_input_dialogs(
                expire=True
            )
        ):
            dialog.add_delivery_option()

        self.assertEqual(
            self.delivery_options(),
            before
        )

        self.assert_premium_controls(
            dialog, False
        )

    def test_subscription_expires_during_delivery_delete(self):
        dialog = self.create_dialog()

        before = self.delivery_options()

        dialog.delivery_table.setCurrentCell(0, 0)

        self.confirm_delivery_delete(
            dialog,
            expire=True
        )

        self.assertEqual(
            self.delivery_options(),
            before
        )

        self.assert_premium_controls(
            dialog, False
        )

    def test_free_purchase_defaults(self):
        self.set_status(FREE)

        dialog = self.create_dialog()

        self.assertTrue(
            dialog.default_purchase_price_combo.isEnabled()
        )

        self.assertTrue(
            dialog.default_purchase_shipping_combo.isEnabled()
        )

        self.select_combo_value(
            dialog.default_purchase_price_combo,
            self.purchase_options[1]
        )

        self.select_combo_value(
            dialog.default_purchase_shipping_combo,
            self.purchase_options[1]
        )

        self.save_purchase.assert_called_with(
            self.purchase_options[1],
            self.purchase_options[1]
        )

        self.assertEqual(
            self.saved_delivery_default(),
            1
        )

        self.assertEqual(
            self.saved_commission_default(),
            "formula"
        )


if __name__ == "__main__":
    unittest.main()