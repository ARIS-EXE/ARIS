import os
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QPixmap

from licensing.license_format import create_request, encode_request
from licensing.purchase_info import get_payment_id, PAYMENT_URL, VK_COMMUNITY_URL
from ui import subscription_request_dialog as ui


class SubscriptionPurchaseDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.items = []
        for months, kind in ((3, 'purchase'), (6, 'renewal'), (12, 'purchase')):
            request = create_request('test@example.com', kind, months)
            self.items.append({**request, 'token': encode_request(request)})
        self.licenses = []
        for name, kwargs in (
            ('check_subscription_status', {'return_value': {'status': ui.TRIAL_ACTIVE, 'paid_expires_at': None}}),
            ('load_profile', {'return_value': {'profile': {'email': 'test@example.com'}}}),
            ('list_activation_requests', {'side_effect': lambda *_: self.items}),
            ('list_licenses', {'side_effect': lambda *_: self.licenses}),
        ):
            patcher = patch.object(ui, name, **kwargs)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.dialog = ui.SubscriptionRequestDialog('unused-test-profile.db')
        self.addCleanup(self.dialog.deleteLater)
        self.addCleanup(self.dialog.close)

    def select(self, index):
        item = self.items[index]
        self.dialog.history_combo.setCurrentIndex(self.dialog.history_combo.findData(item['request_id']))
        return item

    def payment_buttons(self):
        d = self.dialog
        return (d.copy_amount_button, d.copy_payment_id_button, d.payment_link_button,
                d.payment_qr_button, d.copy_application_button)

    def test_saved_requests_drive_payment_and_token(self):
        for index, price in enumerate(('490 ₽', '890 ₽', '1 490 ₽')):
            with self.subTest(index=index):
                item = self.select(index)
                self.assertEqual(self.dialog.payment_amount_label.text(), price)
                self.assertEqual(self.dialog.payment_id_label.text(), get_payment_id(item['request_id']))
                self.assertEqual(self.dialog.token_edit.toPlainText(), item['token'])
                self.assertTrue(all(b.isEnabled() for b in self.payment_buttons()))

    def test_radio_change_does_not_change_saved_payment(self):
        item = self.select(0)
        self.dialog.duration_group.button(6).setChecked(True)
        self.assertEqual(self.dialog.payment_amount_label.text(), '490 ₽')
        self.assertEqual(self.dialog.payment_id_label.text(), get_payment_id(item['request_id']))
        self.assertEqual(self.dialog.token_edit.toPlainText(), item['token'])

    def test_empty_history_disables_payment(self):
        self.items.clear()
        self.dialog._load_history()
        self.assertTrue(all(not b.isEnabled() for b in self.payment_buttons()))
        self.assertFalse(self.dialog.copy_button.isEnabled())
        self.assertEqual(self.dialog.payment_amount_label.text(), '—')
        self.assertEqual(self.dialog.payment_id_label.text(), '—')
        self.assertEqual(self.dialog.token_edit.toPlainText(), '')

    def test_used_request_cannot_open_payment(self):
        item = self.items[0]
        self.licenses.append({'request_id': item['request_id']})
        self.dialog._load_history(item['request_id'])
        self.assertTrue(all(not b.isEnabled() for b in self.payment_buttons()))
        self.assertTrue(self.dialog.copy_button.isEnabled())
        self.assertIsNone(self.dialog._get_payable_request())
        with patch.object(ui, 'QDesktopServices') as desktop:
            self.dialog._open_payment_page()
            desktop.openUrl.assert_not_called()
        self.select(1)
        self.assertTrue(all(b.isEnabled() for b in self.payment_buttons()))

    def test_copy_payment_details_and_token(self):
        item = self.select(1)
        self.dialog._copy_payment_amount()
        self.assertEqual(self.app.clipboard().text(), '890')
        self.dialog._copy_payment_id()
        self.assertEqual(self.app.clipboard().text(), get_payment_id(item['request_id']))
        self.dialog._copy_request()
        self.assertEqual(self.app.clipboard().text(), item['token'])

    def test_application_matches_selected_request(self):
        for index, price in ((0, '490 ₽'), (1, '890 ₽'), (2, '1 490 ₽')):
            with self.subTest(index=index):
                item = self.select(index)
                self.dialog._copy_purchase_application()
                text = self.app.clipboard().text()
                self.assertIn('Аккаунт: test@example.com', text)
                self.assertIn(f'Стоимость: {price}', text)
                self.assertIn(f'Идентификатор платежа: {get_payment_id(item["request_id"])}', text)
                word = 'месяца' if item['requested_months'] == 3 else 'месяцев'
                self.assertIn(f'Срок подписки: {item["requested_months"]} {word}', text)
                kind = 'Продление подписки' if item['request_type'] == 'renewal' else 'Приобретение подписки'
                self.assertIn(f'Тип заявки: {kind}', text)
                self.assertTrue(text.endswith(item['token']))

    def test_links_use_configured_urls_without_network(self):
        self.select(2)
        with patch.object(ui, 'QDesktopServices') as desktop:
            desktop.openUrl.return_value = True
            self.dialog._open_payment_page()
            self.assertEqual(desktop.openUrl.call_args.args[0].toString(), PAYMENT_URL)
            self.dialog._open_vk_community()
            self.assertEqual(desktop.openUrl.call_args.args[0].toString(), VK_COMMUNITY_URL)
            self.assertEqual(desktop.openUrl.call_count, 2)

    def test_qr_resource_loads(self):
        path = Path(ui.__file__).resolve().parents[1] / 'assets' / 'payment_qr.jpg'
        self.assertTrue(path.is_file())
        self.assertFalse(QPixmap(str(path)).isNull())


if __name__ == '__main__':
    unittest.main()
