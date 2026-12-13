from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QLabel,
    QLineEdit,
    QPushButton,
    QMessageBox,
    QVBoxLayout,
    QHBoxLayout,
)

from licensing.profile_manager import normalize_email


class RegistrationDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)

        self.email = None

        self.setWindowTitle("Регистрация — ARIS")
        self.setMinimumWidth(460)
        self.setModal(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)

        # Заголовок
        title = QLabel("Создание аккаунта ARIS")

        font = title.font()
        font.setPointSize(14)
        font.setBold(True)

        title.setFont(font)
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)

        layout.addWidget(title)

        # Описание
        description = QLabel(
            "Для начала работы с программой укажите "
            "адрес электронной почты."
        )
        description.setWordWrap(True)

        layout.addWidget(description)

        # Электронная почта
        email_label = QLabel("Электронная почта:")
        layout.addWidget(email_label)

        self.email_edit = QLineEdit()
        self.email_edit.setPlaceholderText(
            "example@mail.com"
        )
        self.email_edit.setMaxLength(254)

        layout.addWidget(self.email_edit)

        layout.addSpacing(8)

        # Информация о пробном периоде
        trial_title = QLabel("Пробный период")

        font = trial_title.font()
        font.setBold(True)
        trial_title.setFont(font)

        layout.addWidget(trial_title)

        trial_description = QLabel(
            "При первом создании аккаунта вам доступны "
            "все функции программы в течение 90 дней.\n\n"
            "После окончания пробного периода основной "
            "функционал ARIS остаётся бесплатным."
        )
        trial_description.setWordWrap(True)

        layout.addWidget(trial_description)

        # Информация о переносе данных
        transfer_label = QLabel(
            "Используйте этот же адрес электронной почты "
            "при переносе данных на другой компьютер."
        )
        transfer_label.setWordWrap(True)

        layout.addWidget(transfer_label)

        layout.addSpacing(8)

        # Кнопки
        buttons_layout = QHBoxLayout()
        buttons_layout.addStretch()

        self.exit_button = QPushButton("Выйти")
        self.exit_button.clicked.connect(self.reject)

        self.create_button = QPushButton("Создать аккаунт")
        self.create_button.clicked.connect(self.confirm_email)
        self.create_button.setDefault(True)

        buttons_layout.addWidget(self.exit_button)
        buttons_layout.addWidget(self.create_button)

        layout.addLayout(buttons_layout)

        self.email_edit.setFocus()

    def confirm_email(self):
        try:
            email = normalize_email(
                self.email_edit.text()
            )

        except ValueError as exc:
            QMessageBox.warning(
                self,
                "Некорректный адрес",
                str(exc)
            )

            self.email_edit.setFocus()
            self.email_edit.selectAll()
            return

        self.email_edit.setText(email)

        message = QMessageBox(self)

        message.setWindowTitle(
            "Подтверждение регистрации"
        )

        message.setIcon(QMessageBox.Icon.Warning)

        message.setTextFormat(
            Qt.TextFormat.PlainText
        )

        message.setText(
            "Вы указали следующий адрес электронной почты:\n\n"
            f"{email}\n\n"
            "К этому адресу будут привязаны "
            "ваша база данных и подписка ARIS."
        )

        message.setInformativeText(
            "Убедитесь, что у вас есть доступ "
            "к указанному почтовому ящику.\n\n"
            "В случае покупки подписки ключ активации "
            "будет отправлен на этот адрес.\n\n"
            "Изменение адреса электронной почты "
            "после регистрации не предусмотрено.\n\n"
            "Продолжить создание аккаунта?"
        )

        change_button = message.addButton(
            "Изменить",
            QMessageBox.ButtonRole.RejectRole
        )

        confirm_button = message.addButton(
            "Продолжить",
            QMessageBox.ButtonRole.AcceptRole
        )

        message.setDefaultButton(change_button)
        message.setEscapeButton(change_button)

        message.exec()

        if message.clickedButton() == confirm_button:
            self.email = email
            self.accept()

        else:
            self.email_edit.setFocus()
            self.email_edit.selectAll()