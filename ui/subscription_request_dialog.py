from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QHBoxLayout,
    QGridLayout,
    QWidget,
    QScrollArea,
    QFrame,
    QSizePolicy,
    QGroupBox,
    QRadioButton,
    QButtonGroup,
    QComboBox,
    QPlainTextEdit,
    QMessageBox,
)
from backup.backup_manager import backup_after_licensing_change
from licensing.purchase_info import (
    SUBSCRIPTION_PRICES,
    subscription_plan_label,
    get_subscription_price,
    format_price,
    get_payment_id,
    PAYMENT_URL,
    VK_COMMUNITY_URL,
)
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
        # Размер окна ограничиваем доступной областью экрана при открытии.
        screen = self.screen() or QApplication.primaryScreen()
        available = screen.availableGeometry()
        self.resize(
            min(1100, max(320, available.width() - 48)),
            min(700, max(240, available.height() - 80)),
        )

        outer_layout = QVBoxLayout(self)
        outer_layout.setSpacing(8)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer_layout.addWidget(scroll, 1)

        content = QWidget()
        scroll.setWidget(content)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 8, 0)
        layout.setSpacing(10)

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

        # Две колонки, две общие строки: история и оплата на одном уровне.
        columns = QGridLayout()
        columns.setHorizontalSpacing(12)
        columns.setVerticalSpacing(12)
        columns.setColumnStretch(0, 1)
        columns.setColumnStretch(1, 1)
        columns.setRowStretch(1, 1)
        layout.addLayout(columns, 1)

        # Верхняя левая часть: тариф и создание запроса.
        left_top = QWidget()
        left_top_layout = QVBoxLayout(left_top)
        left_top_layout.setContentsMargins(0, 0, 0, 0)
        left_top_layout.setSpacing(8)

        # Выбор срока подписки
        duration_box = QGroupBox("Срок подписки")
        duration_layout = QVBoxLayout(duration_box)

        self.duration_group = QButtonGroup(self)

        for months in SUBSCRIPTION_PRICES:
            radio = QRadioButton(
                subscription_plan_label(months)
            )

            self.duration_group.addButton(
                radio,
                months
            )

            duration_layout.addWidget(radio)

            if months == 12:
                radio.setChecked(True)

        left_top_layout.addWidget(duration_box)

        self.create_button = QPushButton(
            "Сформировать запрос"
        )
        self.create_button.setMinimumHeight(34)

        self.create_button.clicked.connect(
            self._create_request
        )

        left_top_layout.addWidget(self.create_button)

        left_top_layout.addWidget(self._label(
            "Передайте сформированный код администратору ARIS. "
            "Создание запроса не является оплатой "
            "или активацией подписки."
        ))
        left_top_layout.addWidget(self._label(
            "Если вы уже отправили запрос, "
            "не создавайте новый без необходимости."
        ))
        left_top_layout.addStretch(1)
        columns.addWidget(left_top, 0, 0)

        # История запросов
        history_box = QGroupBox(
            "Ранее сформированные запросы"
        )

        history_layout = QVBoxLayout(history_box)

        self.history_combo = QComboBox()

        self.history_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.history_combo.setMinimumContentsLength(30)

        history_layout.addWidget(
            self.history_combo
        )
        # Данные оплаты выбранного запроса
        payment_box = QGroupBox(
            "Данные для оплаты"
        )

        payment_layout = QVBoxLayout(payment_box)

        payment_layout.addWidget(self._label(
            "Сумма и идентификатор соответствуют "
            "выбранному сохранённому запросу."
        ))

        payment_layout.addWidget(
            self._label("Сумма к оплате:")
        )

        amount_layout = QHBoxLayout()

        self.payment_amount_label = self._label("—")

        self.payment_amount_label.setStyleSheet(
            "font-size: 22px; font-weight: bold;"
        )

        self.copy_amount_button = QPushButton(
            "Копировать сумму"
        )

        self.copy_amount_button.setEnabled(False)

        self.copy_amount_button.clicked.connect(
            self._copy_payment_amount
        )

        amount_layout.addWidget(
            self.payment_amount_label, 1
        )

        amount_layout.addWidget(
            self.copy_amount_button
        )

        payment_layout.addLayout(amount_layout)

        payment_layout.addWidget(
            self._label("Идентификатор платежа:")
        )

        payment_id_layout = QHBoxLayout()

        self.payment_id_label = self._label("—")

        self.payment_id_label.setStyleSheet(
            "font-size: 16px; font-weight: bold;"
        )

        self.payment_id_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )

        self.copy_payment_id_button = QPushButton(
            "Копировать код"
        )

        self.copy_payment_id_button.setEnabled(False)

        self.copy_payment_id_button.clicked.connect(
            self._copy_payment_id
        )

        payment_id_layout.addWidget(
            self.payment_id_label, 1
        )

        payment_id_layout.addWidget(
            self.copy_payment_id_button
        )

        payment_layout.addLayout(payment_id_layout)

        self.payment_hint = self._label("")

        payment_layout.addWidget(
            self.payment_hint
        )
        payment_buttons_layout = QHBoxLayout()

        self.payment_link_button = QPushButton(
            "Перейти к оплате"
        )

        self.payment_link_button.setMinimumHeight(34)
        self.payment_link_button.setEnabled(False)

        self.payment_link_button.clicked.connect(
            self._open_payment_page
        )

        self.payment_qr_button = QPushButton(
            "Показать QR-код"
        )

        self.payment_qr_button.setMinimumHeight(34)
        self.payment_qr_button.setEnabled(False)

        self.payment_qr_button.clicked.connect(
            self._show_payment_qr
        )

        payment_buttons_layout.addWidget(
            self.payment_link_button, 1
        )

        payment_buttons_layout.addWidget(
            self.payment_qr_button, 1
        )

        payment_layout.addLayout(
            payment_buttons_layout
        )
        columns.addWidget(payment_box, 1, 1, Qt.AlignmentFlag.AlignTop)
        # Инструкция по приобретению подписки
        instruction_box = QGroupBox(
            "Как получить лицензию"
        )

        instruction_layout = QVBoxLayout(
            instruction_box
        )

        instruction_layout.setSpacing(6)

        instruction_layout.addWidget(self._label(
            "1. Выберите срок подписки и сформируйте запрос.\n"
            "2. Перейдите к оплате или отсканируйте QR-код. "
            "Введите указанную сумму и идентификатор "
            "платежа в комментарии, если это позволяет банк.\n"
            "3. После оплаты скопируйте заявку и отправьте "
            "её в личные сообщения официального "
            "сообщества ARIS ВКонтакте.\n"
            "4. После проверки поступления оплаты "
            "вы получите лицензионный ключ и чек.\n"
            "5. Откройте страницу аккаунта ARIS, "
            "нажмите «Активировать лицензию» "
            "и вставьте полученный ключ."
        ))

        instruction_layout.addWidget(self._label(
            "Если указать идентификатор при оплате "
            "не удалось, сообщите дату, время и сумму "
            "перевода вместе с заявкой."
        ))

        repeat_payment_hint = self._label(
            "Если вы уже оплатили выбранный запрос, "
            "не оплачивайте его повторно."
        )

        repeat_payment_hint.setStyleSheet(
            "font-weight: bold;"
        )

        instruction_layout.addWidget(
            repeat_payment_hint
        )

        self.copy_application_button = QPushButton(
            "Копировать заявку"
        )

        self.copy_application_button.setMinimumHeight(34)
        self.copy_application_button.setEnabled(False)

        self.copy_application_button.clicked.connect(
            self._copy_purchase_application
        )

        application_buttons_layout = QHBoxLayout()
        application_buttons_layout.addWidget(
            self.copy_application_button, 1
        )

        self.vk_community_button = QPushButton(
            "Открыть сообщество"
        )

        self.vk_community_button.setMinimumHeight(34)

        self.vk_community_button.clicked.connect(
            self._open_vk_community
        )

        self.vk_community_button.setToolTip(
            "Открыть официальное сообщество ARIS ВКонтакте"
        )
        application_buttons_layout.addWidget(
            self.vk_community_button, 1
        )
        instruction_layout.addLayout(application_buttons_layout)
        columns.addWidget(instruction_box, 0, 1)

        # Нижняя левая часть: код непосредственно под списком запросов.
        history_layout.addWidget(self._label("Запрос на активацию:"))
        self.token_edit = QPlainTextEdit()
        self.token_edit.setReadOnly(True)
        self.token_edit.setMinimumHeight(160)
        self.token_edit.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )
        self.token_edit.setPlaceholderText(
            "Здесь появится код запроса"
        )

        history_layout.addWidget(self.token_edit, 1)

        self.copy_button = QPushButton(
            "Скопировать запрос"
        )
        self.copy_button.setMinimumHeight(32)
        self.copy_button.setEnabled(False)

        self.copy_button.clicked.connect(
            self._copy_request
        )

        history_layout.addWidget(self.copy_button)

        columns.addWidget(history_box, 1, 0)

        # Статус и закрытие всегда видны, даже при прокрутке содержимого.
        footer_layout = QHBoxLayout()
        self.status_label = self._label("")
        footer_layout.addWidget(self.status_label, 1)

        close_button = QPushButton("Закрыть")
        close_button.setMinimumHeight(34)
        close_button.setMinimumWidth(110)
        close_button.clicked.connect(self.accept)
        footer_layout.addWidget(close_button)
        outer_layout.addLayout(footer_layout)

        # Подключаем сигнал после создания всех зависимых элементов.
        self.history_combo.currentIndexChanged.connect(self._show_request)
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
        self.used_request_ids = used_ids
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
        self.history_combo.setToolTip(self.history_combo.currentText())
        request_id = self.history_combo.currentData()
        item = self.requests.get(request_id)

        self.token_edit.clear()
        self.status_label.clear()

        self.payment_amount_label.setText("—")
        self.payment_id_label.setText("—")

        self.copy_amount_button.setEnabled(False)
        self.copy_payment_id_button.setEnabled(False)
        self.payment_link_button.setEnabled(False)
        self.payment_qr_button.setEnabled(False)
        self.copy_application_button.setEnabled(False)
        self.payment_hint.clear()

        if item is None:
            self.copy_button.setEnabled(False)

            self.payment_hint.setText(
                "Выберите срок подписки и сформируйте "
                "запрос для получения данных оплаты."
            )

            return

        self.token_edit.setPlainText(
            item["token"]
        )

        self.copy_button.setEnabled(True)

        price = get_subscription_price(
            item["requested_months"]
        )

        payment_id = get_payment_id(
            item["request_id"]
        )

        self.payment_amount_label.setText(
            format_price(price)
        )

        self.payment_id_label.setText(
            payment_id
        )

        if request_id in self.used_request_ids:
            self.payment_hint.setText(
                "Этот запрос уже использован "
                "для активации лицензии. "
                "Не оплачивайте его повторно."
            )

            return

        self.copy_amount_button.setEnabled(True)
        self.copy_payment_id_button.setEnabled(True)
        self.payment_link_button.setEnabled(True)
        self.payment_qr_button.setEnabled(True)
        self.copy_application_button.setEnabled(True)
        self.payment_hint.setText(
            "При оплате укажите идентификатор "
            "в комментарии к переводу, "
            "если это позволяет ваш банк."
        )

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

    def _copy_payment_amount(self):
        request_id = self.history_combo.currentData()
        item = self.requests.get(request_id)

        if (
            item is None
            or request_id in self.used_request_ids
        ):
            return

        price = get_subscription_price(
            item["requested_months"]
        )

        QApplication.clipboard().setText(
            str(price)
        )

        self.status_label.setText(
            "Сумма оплаты скопирована."
        )

    def _copy_payment_id(self):
        request_id = self.history_combo.currentData()
        item = self.requests.get(request_id)

        if (
            item is None
            or request_id in self.used_request_ids
        ):
            return

        payment_id = get_payment_id(
            item["request_id"]
        )

        QApplication.clipboard().setText(
            payment_id
        )

        self.status_label.setText(
            "Идентификатор платежа скопирован."
        )

    def _get_payable_request(self):
        request_id = self.history_combo.currentData()

        item = self.requests.get(request_id)

        if (
            item is None
            or request_id in self.used_request_ids
        ):
            return None

        return item

    def _open_payment_page(self):
        if self._get_payable_request() is None:
            return

        opened = QDesktopServices.openUrl(
            QUrl(PAYMENT_URL)
        )

        if not opened:
            QMessageBox.warning(
                self,
                "Ошибка",
                "Не удалось открыть страницу оплаты. "
                "Воспользуйтесь QR-кодом."
            )

    def _show_payment_qr(self):
        item = self._get_payable_request()

        if item is None:
            return

        qr_path = (
            Path(__file__).resolve().parents[1]
            / "assets"
            / "payment_qr.jpg"
        )

        pixmap = QPixmap(str(qr_path))

        if pixmap.isNull():
            QMessageBox.warning(
                self,
                "Ошибка",
                "Не удалось загрузить QR-код оплаты. "
                "Воспользуйтесь переходом "
                "на страницу оплаты."
            )
            return

        price = get_subscription_price(
            item["requested_months"]
        )

        payment_id = get_payment_id(
            item["request_id"]
        )

        dialog = QDialog(self)

        dialog.setWindowTitle(
            "Оплата подписки ARIS"
        )

        dialog.setMinimumWidth(380)

        layout = QVBoxLayout(dialog)
        layout.setSpacing(12)

        amount_label = self._label(
            "Сумма к оплате: "
            + format_price(price)
        )

        amount_label.setStyleSheet(
            "font-size: 20px; font-weight: bold;"
        )

        amount_label.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )

        layout.addWidget(amount_label)

        id_label = self._label(
            "Идентификатор платежа:\n"
            + payment_id
        )

        id_label.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )

        id_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )

        layout.addWidget(id_label)

        qr_label = QLabel()

        qr_label.setPixmap(
            pixmap.scaled(
                300,
                300,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation
            )
        )

        qr_label.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )

        qr_label.setStyleSheet(
            "background-color: white;"
            "padding: 24px;"
        )

        layout.addWidget(
            qr_label,
            alignment=Qt.AlignmentFlag.AlignCenter
        )

        instruction = self._label(
            "Отсканируйте QR-код смартфоном. "
            "Введите указанную сумму вручную. "
            "Если ваш банк позволяет добавить "
            "комментарий к переводу, укажите "
            "идентификатор платежа."
        )

        layout.addWidget(instruction)

        copy_button = QPushButton(
            "Копировать идентификатор"
        )

        copy_button.clicked.connect(
            lambda: QApplication.clipboard().setText(
                payment_id
            )
        )

        layout.addWidget(copy_button)

        close_button = QPushButton("Закрыть")

        close_button.clicked.connect(
            dialog.accept
        )

        layout.addWidget(close_button)

        dialog.exec()

    def _copy_purchase_application(self):
        item = self._get_payable_request()

        if item is None:
            return

        months = item["requested_months"]

        price = get_subscription_price(months)

        payment_id = get_payment_id(
            item["request_id"]
        )

        word = (
            "месяца" if months == 3
            else "месяцев"
        )

        request_type = (
            "Продление подписки"
            if item["request_type"] == "renewal"
            else "Приобретение подписки"
        )

        application = (
            "Заявка на подписку ARIS\n\n"
            f"Аккаунт: {item['email']}\n"
            f"Тип заявки: {request_type}\n"
            f"Срок подписки: {months} {word}\n"
            f"Стоимость: {format_price(price)}\n"
            f"Идентификатор платежа: {payment_id}\n"
            "\n"
            "Запрос на активацию:\n"
            f"{item['token']}"
        )

        QApplication.clipboard().setText(
            application
        )

        self.status_label.setText(
            "Заявка скопирована. "
            "Отправьте её в личные сообщения "
            "сообщества ARIS после оплаты."
        )

    def _open_vk_community(self):
        opened = QDesktopServices.openUrl(
            QUrl(VK_COMMUNITY_URL)
        )

        if not opened:
            QMessageBox.warning(
                self,
                "Ошибка",
                "Не удалось открыть сообщество ARIS.\n\n"
                + VK_COMMUNITY_URL
            )