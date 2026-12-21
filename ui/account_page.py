from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import (
    QWidget,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QHBoxLayout,
    QFormLayout,
    QGroupBox,
    QProgressBar,
    QScrollArea,
    QFrame,
    QMessageBox,
)

from app_paths import PROFILE_DB_PATH
from licensing.purchase_info import (
    SUBSCRIPTION_PRICES,
    subscription_plan_label,
)
from licensing.profile_manager import load_profile, TRIAL_DAYS
from licensing.subscription_manager import (
    check_subscription_status,
    TRIAL_ACTIVE,
    PAID_ACTIVE,
    FREE,
    CLOCK_ROLLBACK,
    SUBSCRIPTION_ERROR,
)
from ui.subscription_request_dialog import (
    SubscriptionRequestDialog,
)
from ui.license_activation_dialog import (
    LicenseActivationDialog,
)
from ui.license_history_dialog import (
    LicenseHistoryDialog,
)

class AccountPage(QWidget):
    def __init__(self, parent=None, *, profile_db_path=PROFILE_DB_PATH):
        super().__init__(parent)
        self.profile_db_path = profile_db_path

        layout = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        layout.addWidget(scroll)

        content = QWidget()
        scroll.setWidget(content)
        content_layout = QHBoxLayout(content)
        content_layout.setContentsMargins(12, 12, 12, 12)

        panel = QWidget()
        panel.setMaximumWidth(820)
        content_layout.addStretch(1)
        content_layout.addWidget(panel, 10)
        content_layout.addStretch(1)

        page_layout = QVBoxLayout(panel)
        page_layout.setContentsMargins(0, 0, 0, 0)
        page_layout.setSpacing(16)

        title = QLabel("Мой аккаунт")
        title.setStyleSheet("font-size: 24px; font-weight: bold;")
        page_layout.addWidget(title)

        # Профиль
        profile_box = QGroupBox("Аккаунт ARIS")
        profile_layout = QFormLayout(profile_box)
        profile_layout.setContentsMargins(16, 20, 16, 16)
        profile_layout.setSpacing(10)
        self.email_label = self._label("—")
        self.email_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self.email_label.setStyleSheet("font-size: 17px; font-weight: bold;")
        self.registration_label = self._label("—")
        profile_layout.addRow("Email:", self.email_label)
        profile_layout.addRow("Дата регистрации:", self.registration_label)
        page_layout.addWidget(profile_box)

        # Подписка
        subscription_box = QGroupBox("Моя подписка")
        subscription_layout = QVBoxLayout(subscription_box)
        subscription_layout.setContentsMargins(16, 20, 16, 16)
        subscription_layout.setSpacing(12)

        self.status_label = self._label("")
        self.status_label.setStyleSheet("font-size: 17px; font-weight: bold;")
        subscription_layout.addWidget(self.status_label)

        self.remaining_label = self._label("")
        self.remaining_label.setStyleSheet("font-size: 30px; font-weight: bold;")
        subscription_layout.addWidget(self.remaining_label)

        self.progress = QProgressBar()
        self.progress.setRange(0, TRIAL_DAYS)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(12)
        self.progress.setAccessibleName("Оставшиеся дни пробного периода")
        self.progress.setStyleSheet(
            "QProgressBar { border: 1px solid palette(mid); border-radius: 5px; }"
            "QProgressBar::chunk { background: #29945e; border-radius: 4px; }"
        )
        subscription_layout.addWidget(self.progress)

        dates_layout = QFormLayout()

        self.start_label = self._label("—")
        self.end_label = self._label("—")
        self.paid_end_label = self._label("—")
        self.access_end_label = self._label("—")

        dates_layout.addRow(
            "Начало пробного периода:",
            self.start_label
        )

        dates_layout.addRow(
            "Окончание пробного периода:",
            self.end_label
        )

        dates_layout.addRow(
            "Окончание платной подписки:",
            self.paid_end_label
        )

        dates_layout.addRow(
            "Доступ к платным функциям до:",
            self.access_end_label
        )

        subscription_layout.addLayout(dates_layout)

        self.message_label = self._label("")
        subscription_layout.addWidget(self.message_label)

        buttons_layout = QHBoxLayout()
        self.purchase_button = QPushButton("Купить подписку")
        self.activation_button = QPushButton("Активировать лицензию")
        for button in (self.purchase_button, self.activation_button):
            button.setMinimumHeight(34)
            button.setEnabled(False)
            button.setToolTip("Функция пока не подключена")
            buttons_layout.addWidget(button, 1)
        self.purchase_button.clicked.connect(
            self._open_subscription_request
        )
        self.activation_button.clicked.connect(
            self._open_license_activation
        )

        self.activation_button.setToolTip(
            "Активировать лицензию из файла "
            "или текстового ключа"
        )
        self.purchase_button.setToolTip(
            "Сформировать запрос на подписку"
        )

        subscription_layout.addLayout(buttons_layout)
        self.history_button = QPushButton(
            "История лицензий"
        )

        self.history_button.setMinimumHeight(34)
        self.history_button.setEnabled(False)

        self.history_button.clicked.connect(
            self._open_license_history
        )

        subscription_layout.addWidget(
            self.history_button
        )
        prices_title = self._label(
            "Стоимость подписки"
        )

        prices_title.setStyleSheet(
            "font-size: 15px; font-weight: bold;"
        )

        subscription_layout.addWidget(prices_title)

        for months in SUBSCRIPTION_PRICES:
            subscription_layout.addWidget(
                self._label(
                    subscription_plan_label(months)
                )
            )

        subscription_layout.addWidget(self._label(
            "Для приобретения или продления подписки "
            "нажмите соответствующую кнопку и следуйте "
            "инструкции по оплате и получению лицензии."
        ))

        subscription_layout.addWidget(self._label(
            "Оплата производится один раз за выбранный "
            "период. Автоматическое продление отсутствует."
        ))
        page_layout.addWidget(subscription_box)

        # Возможности подписки
        features_box = QGroupBox("Возможности подписки")
        features_layout = QVBoxLayout(features_box)
        features_layout.setContentsMargins(16, 20, 16, 16)

        for feature in (
            "Расширенные настройки доставки и упаковки",
            "Настройка формулы комиссии",
            "Расширенная аналитика (в разработке)",
        ):
            features_layout.addWidget(
                self._label("• " + feature)
            )

        features_layout.addWidget(self._label(
            "Расширенная аналитика входит в стоимость "
            "подписки и станет доступна после её выпуска "
            "без дополнительной оплаты."
        ))

        features_layout.addWidget(self._label(
            "Все доступные платные возможности можно "
            "использовать в течение 90-дневного "
            "пробного периода."
        ))

        page_layout.addWidget(features_box)

        footer_title = QLabel("Ваши данные всегда доступны")
        footer_title.setStyleSheet("font-weight: bold;")
        page_layout.addWidget(footer_title)
        page_layout.addWidget(self._label(
            "После окончания подписки основной функционал ARIS "
            "остаётся бесплатным. Ваши товары и документы сохраняются."
        ))
        page_layout.addStretch(1)

    @staticmethod
    def _label(text):
        label = QLabel(text)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        return label

    @staticmethod
    def _format_date(value, with_time=False):
        moment = datetime.fromisoformat(value).astimezone()
        return moment.strftime("%d.%m.%Y %H:%M:%S" if with_time else "%d.%m.%Y")

    @staticmethod
    def _days_text(days):
        if 11 <= days % 100 <= 14:
            word = "дней"
        elif days % 10 == 1:
            word = "день"
        elif days % 10 in (2, 3, 4):
            word = "дня"
        else:
            word = "дней"
        return f"{days} {word}"

    def _set_status(self, text, kind=None):
        dark = self.palette().color(QPalette.ColorRole.Window).lightness() < 128
        colors = {
            "active": "#70cf9a" if dark else "#137044",
            "warning": "#ffd27a" if dark else "#965900",
        }
        style = "font-size: 17px; font-weight: bold;"
        if kind in colors:
            style += f" color: {colors[kind]};"
        self.status_label.setStyleSheet(style)
        self.status_label.setText(text)

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()


    def _open_subscription_request(self):
        try:
            dialog = SubscriptionRequestDialog(
                self.profile_db_path,
                self
            )

            dialog.exec()

        except Exception as error:
            QMessageBox.warning(
                self,
                "Ошибка",
                str(error)
            )

        finally:
            self.refresh()

    def _open_license_activation(self):
        try:
            dialog = LicenseActivationDialog(
                self.profile_db_path,
                self
            )

            dialog.exec()

        except Exception as error:
            QMessageBox.warning(
                self,
                "Ошибка",
                str(error)
            )

        finally:
            self.refresh()

    def _open_license_history(self):
        try:
            dialog = LicenseHistoryDialog(
                self.profile_db_path,
                self
            )

            dialog.exec()

        except Exception as error:
            QMessageBox.warning(
                self,
                "Ошибка просмотра истории",
                str(error)
            )

        finally:
            self.refresh()

    def refresh(self):
        # Очищаем старые значения.
        self.email_label.setText("—")
        self.registration_label.setText("—")
        self.start_label.setText("—")
        self.end_label.setText("—")
        self.paid_end_label.setText("—")
        self.access_end_label.setText("—")

        self.remaining_label.clear()
        self.remaining_label.hide()

        self.progress.setValue(0)
        self.progress.hide()

        self.message_label.clear()

        self.purchase_button.setText("Купить подписку")
        self.purchase_button.setEnabled(False)
        self.activation_button.setEnabled(False)
        self.history_button.setEnabled(False)
        try:
            state = load_profile(self.profile_db_path)

            if state is None:
                raise ValueError("Профиль не создан")

            profile = state["profile"]
            self.history_button.setEnabled(True)
            self.email_label.setText(
                profile["email"]
            )

            self.registration_label.setText(
                self._format_date(
                    profile["registered_at"]
                )
            )

            result = check_subscription_status(
                self.profile_db_path
            )

            status = result["status"]
            trial = result["trial"]
            self.purchase_button.setEnabled(
                status in (
                    TRIAL_ACTIVE,
                    PAID_ACTIVE,
                    FREE,
                )
            )
            self.activation_button.setEnabled(
                status in (
                    TRIAL_ACTIVE,
                    PAID_ACTIVE,
                    FREE,
                )
            )
            if trial is not None:
                self.start_label.setText(
                    self._format_date(
                        trial["started_at"],
                        True
                    )
                )

                self.end_label.setText(
                    self._format_date(
                        trial["expires_at"],
                        True
                    )
                )

            if result["paid_expires_at"]:
                self.paid_end_label.setText(
                    self._format_date(
                        result["paid_expires_at"],
                        True
                    )
                )

                self.purchase_button.setText(
                    "Продлить подписку"
                )

            else:
                self.paid_end_label.setText(
                    "Нет активированных лицензий"
                )

            if result["access_expires_at"]:
                self.access_end_label.setText(
                    self._format_date(
                        result["access_expires_at"],
                        True
                    )
                )

            # Активный пробный период
            if status == TRIAL_ACTIVE:
                self._set_status(
                    "Пробный период активен",
                    "active"
                )

                days = result["remaining_days"]

                self.remaining_label.setText(
                    "Осталось: " + self._days_text(days)
                )
                self.remaining_label.show()

                self.progress.setValue(
                    trial["remaining_days"]
                )
                self.progress.show()

                self.message_label.setText(
                    "Пробный период рассчитан на 90 суток. "
                    "Даты указаны по местному времени."
                )

            # Активная платная подписка
            elif status == PAID_ACTIVE:
                self._set_status(
                    "Платная подписка активна",
                    "active"
                )

                self.remaining_label.setText(
                    "Осталось: "
                    + self._days_text(
                        result["remaining_days"]
                    )
                )
                self.remaining_label.show()

                self.purchase_button.setText(
                    "Продлить подписку"
                )

                self.message_label.setText(
                    "Платная подписка действует. "
                    "Даты указаны по местному времени."
                )

            # Бесплатная версия
            elif status == FREE:
                if result["paid_expires_at"]:
                    self._set_status(
                        "Срок подписки истёк"
                    )
                else:
                    self._set_status(
                        "Пробный период завершён"
                    )

                self.remaining_label.setText(
                    "Бесплатная версия"
                )
                self.remaining_label.show()

                self.message_label.setText(
                    "Основные функции ARIS "
                    "остаются доступны."
                )

            # Перевод системного времени назад
            elif status == CLOCK_ROLLBACK:
                self._set_status(
                    "Некорректное системное время",
                    "warning"
                )

                self.paid_end_label.setText("—")

                self.message_label.setText(
                    "Проверьте дату и время компьютера. "
                    "Последнее зафиксированное время: "
                    + self._format_date(
                        trial["last_seen_at"],
                        True
                    )
                    + ". Основные функции ARIS доступны."
                )

            # Ошибка лицензирования
            elif status == SUBSCRIPTION_ERROR:
                self._set_status(
                    "Не удалось определить статус подписки",
                    "warning"
                )

                self.paid_end_label.setText("—")

                self.message_label.setText(
                    (
                        result["error"]
                        or "Ошибка данных лицензирования."
                    )
                    + "\nОсновные функции ARIS доступны."
                )

            else:
                raise ValueError(
                    "Неизвестный статус подписки"
                )

        except Exception as error:
            self.purchase_button.setEnabled(False)
            self.activation_button.setEnabled(False)
            self.remaining_label.hide()
            self.progress.hide()

            self.paid_end_label.setText("—")
            self.access_end_label.setText("—")

            self._set_status(
                "Не удалось определить статус подписки",
                "warning"
            )

            self.message_label.setText(
                str(error)
                + "\nОсновные функции ARIS доступны."
            )
