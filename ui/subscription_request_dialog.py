from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QHBoxLayout,
    QGroupBox,
    QRadioButton,
    QButtonGroup,
    QComboBox,
    QPlainTextEdit,
    QMessageBox,
)
from backup.backup_manager import backup_after_licensing_change
from licensing.profile_manager import load_profile
from licensing.request_manager import (
    create_activation_request,
    list_activation_requests,
)
from licensing.activation_manager import list_licenses
from licensing.subscription_manager import (
    check_subscription_status,
    TRIAL_ACTIVE,
    PAID_ACTIVE,
    FREE,
)


class SubscriptionRequestDialog(QDialog):

    def __init__(self, profile_db_path, parent=None):
        super().__init__(parent)

        self.profile_db_path = profile_db_path
        self.requests = {}
        self.request_type = self._get_request_type()

        state = load_profile(self.profile_db_path)

        if state is None:
            raise ValueError("Профиль не создан")

        email = state["profile"]["email"]

        title = (
            "Покупка подписки ARIS"
            if self.request_type == "purchase"
            else "Продление подписки ARIS"
        )

        self.setWindowTitle(title)
        self.setMinimumWidth(540)

        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        title_label = self._label(title)
        title_label.setStyleSheet(
            "font-size: 20px; font-weight: bold;"
        )
        layout.addWidget(title_label)

        layout.addWidget(self._label("Аккаунт:"))

        email_label = self._label(email)
        email_label.setStyleSheet(
            "font-size: 16px; font-weight: bold;"
        )
        layout.addWidget(email_label)

        # Выбор срока подписки
        duration_box = QGroupBox("Срок подписки")
        duration_layout = QHBoxLayout(duration_box)

        self.duration_group = QButtonGroup(self)

        for months in (3, 6, 12):
            radio = QRadioButton(
                f"{months} месяцев"
            )

            self.duration_group.addButton(
                radio,
                months
            )

            duration_layout.addWidget(radio)

            if months == 12:
                radio.setChecked(True)

        layout.addWidget(duration_box)

        self.create_button = QPushButton(
            "Сформировать запрос"
        )
        self.create_button.setMinimumHeight(34)

        self.create_button.clicked.connect(
            self._create_request
        )

        layout.addWidget(self.create_button)

        # История запросов
        history_box = QGroupBox(
            "Ранее сформированные запросы"
        )

        history_layout = QVBoxLayout(history_box)

        self.history_combo = QComboBox()

        self.history_combo.currentIndexChanged.connect(
            self._show_request
        )

        history_layout.addWidget(
            self.history_combo
        )

        self.token_edit = QPlainTextEdit()
        self.token_edit.setReadOnly(True)
        self.token_edit.setFixedHeight(120)
        self.token_edit.setPlaceholderText(
            "Здесь появится код запроса"
        )

        history_layout.addWidget(self.token_edit)

        self.copy_button = QPushButton(
            "Скопировать запрос"
        )
        self.copy_button.setMinimumHeight(32)
        self.copy_button.setEnabled(False)

        self.copy_button.clicked.connect(
            self._copy_request
        )

        history_layout.addWidget(self.copy_button)

        layout.addWidget(history_box)

        layout.addWidget(self._label(
            "Передайте сформированный код администратору ARIS. "
            "Создание запроса не является оплатой "
            "или активацией подписки."
        ))

        layout.addWidget(self._label(
            "Если вы уже отправили запрос, "
            "не создавайте новый без необходимости."
        ))

        self.status_label = self._label("")
        layout.addWidget(self.status_label)

        close_button = QPushButton("Закрыть")
        close_button.clicked.connect(self.accept)
        layout.addWidget(close_button)

        self._load_history()

    @staticmethod
    def _label(text):
        label = QLabel(text)
        label.setWordWrap(True)
        label.setTextFormat(
            Qt.TextFormat.PlainText
        )
        return label

    def _get_request_type(self):
        result = check_subscription_status(
            self.profile_db_path
        )

        if result["status"] not in (
            TRIAL_ACTIVE,
            PAID_ACTIVE,
            FREE,
        ):
            raise ValueError(
                "Невозможно сформировать запрос. "
                "Проверьте состояние подписки "
                "и системное время."
            )

        return (
            "renewal"
            if result["paid_expires_at"]
            else "purchase"
        )

    def _load_history(self, selected_id=None):
        requests = list_activation_requests(
            self.profile_db_path
        )

        licenses = list_licenses(
            self.profile_db_path
        )

        used_ids = {
            item["request_id"]
            for item in licenses
        }

        self.requests = {
            item["request_id"]: item
            for item in requests
        }

        self.history_combo.blockSignals(True)

        try:
            self.history_combo.clear()

            for item in requests:
                moment = datetime.fromisoformat(
                    item["created_at"]
                ).astimezone()

                date_text = moment.strftime(
                    "%d.%m.%Y %H:%M:%S"
                )

                kind = (
                    "Покупка"
                    if item["request_type"] == "purchase"
                    else "Продление"
                )

                status = (
                    "Использован"
                    if item["request_id"] in used_ids
                    else "Не активирован"
                )

                text = (
                    f"{date_text} | {kind} | "
                    f"{item['requested_months']} мес. | "
                    f"{status}"
                )

                self.history_combo.addItem(
                    text,
                    item["request_id"]
                )

            if not requests:
                self.history_combo.addItem(
                    "Запросов пока нет",
                    None
                )

            elif selected_id is not None:
                index = self.history_combo.findData(
                    selected_id
                )

                if index >= 0:
                    self.history_combo.setCurrentIndex(
                        index
                    )

        finally:
            self.history_combo.blockSignals(False)

        self._show_request()

    def _show_request(self):
        request_id = self.history_combo.currentData()
        item = self.requests.get(request_id)

        self.token_edit.clear()
        self.status_label.clear()

        if item is None:
            self.copy_button.setEnabled(False)
            return

        self.token_edit.setPlainText(
            item["token"]
        )

        self.copy_button.setEnabled(True)

    def _create_request(self):
        try:
            current_type = self._get_request_type()

            if current_type != self.request_type:
                raise ValueError(
                    "Состояние подписки изменилось. "
                    "Закройте окно и откройте его повторно."
                )

            months = self.duration_group.checkedId()

            item = create_activation_request(
                self.request_type,
                months,
                self.profile_db_path
            )

        except Exception as error:
            QMessageBox.warning(
                self,
                "Ошибка создания запроса",
                str(error)
            )
            return

        backup_path = None
        backup_error = None

        try:
            backup_path = backup_after_licensing_change(
                self.profile_db_path
            )

        except Exception as error:
            backup_error = str(error)

        try:
            self._load_history(
                item["request_id"]
            )

            message = "Запрос успешно создан и сохранён."

            if backup_path is not None:
                message += "\nРезервная копия создана."

            elif backup_error is not None:
                message += "\nРезервная копия не создана."

            self.status_label.setText(message)

        except Exception as error:
            QMessageBox.warning(
                self,
                "Запрос сохранён",
                "Запрос записан в БД, "
                "но не удалось обновить историю.\n"
                "Не создавайте его повторно.\n\n"
                + str(error)
            )

        if backup_error is not None:
            QMessageBox.warning(
                self,
                "Ошибка резервного копирования",
                "Запрос уже сохранён. Создавать его повторно не нужно.\n"
                "Создайте резервную копию вручную.\n\n"
                + backup_error
            )

    def _copy_request(self):
        request_id = self.history_combo.currentData()
        item = self.requests.get(request_id)

        if item is None:
            return

        QApplication.clipboard().setText(
            item["token"]
        )

        self.status_label.setText(
            "Код запроса скопирован."
        )