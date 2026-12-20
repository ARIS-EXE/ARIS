from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QHBoxLayout,
    QGroupBox,
    QLineEdit,
    QPlainTextEdit,
    QFileDialog,
    QMessageBox,
)
from backup.backup_manager import backup_after_licensing_change
from licensing.profile_manager import load_profile

from licensing.activation_manager import (
    activate_license,
    activate_license_file,
)

from licensing.subscription_manager import (
    check_subscription_status,
    TRIAL_ACTIVE,
    PAID_ACTIVE,
    FREE,
)


class LicenseActivationDialog(QDialog):

    def __init__(self, profile_db_path, parent=None):
        super().__init__(parent)

        self.profile_db_path = profile_db_path
        self.selected_file = None

        state = load_profile(self.profile_db_path)

        if state is None:
            raise ValueError("Профиль не создан")

        self.setWindowTitle("Активация лицензии ARIS")
        self.setMinimumWidth(540)

        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        title = self._label("Активация лицензии ARIS")
        title.setStyleSheet(
            "font-size: 20px; font-weight: bold;"
        )
        layout.addWidget(title)

        layout.addWidget(self._label("Аккаунт:"))

        email_label = self._label(
            state["profile"]["email"]
        )
        email_label.setStyleSheet(
            "font-size: 16px; font-weight: bold;"
        )
        layout.addWidget(email_label)

        # Активация из файла
        file_box = QGroupBox("Активация из файла")
        file_layout = QVBoxLayout(file_box)

        file_layout.addWidget(self._label(
            "Выберите полученный от администратора "
            "файл лицензии .arislic."
        ))

        path_layout = QHBoxLayout()

        self.file_edit = QLineEdit()
        self.file_edit.setReadOnly(True)
        self.file_edit.setPlaceholderText(
            "Файл не выбран"
        )

        path_layout.addWidget(self.file_edit, 1)

        browse_button = QPushButton("Выбрать файл")
        browse_button.setAutoDefault(False)
        browse_button.clicked.connect(
            self._select_file
        )

        path_layout.addWidget(browse_button)

        file_layout.addLayout(path_layout)

        self.file_button = QPushButton(
            "Активировать файл"
        )
        self.file_button.setMinimumHeight(34)
        self.file_button.setAutoDefault(False)
        self.file_button.setEnabled(False)

        self.file_button.clicked.connect(
            self._activate_file
        )

        file_layout.addWidget(self.file_button)

        layout.addWidget(file_box)

        # Активация текстовым ключом
        text_box = QGroupBox(
            "Активация текстовым ключом"
        )

        text_layout = QVBoxLayout(text_box)

        self.token_edit = QPlainTextEdit()
        self.token_edit.setFixedHeight(120)

        self.token_edit.setPlaceholderText(
            "Вставьте полученный ключ лицензии..."
        )

        text_layout.addWidget(self.token_edit)

        self.text_button = QPushButton(
            "Активировать ключ"
        )
        self.text_button.setMinimumHeight(34)
        self.text_button.setAutoDefault(False)
        self.text_button.setEnabled(False)

        self.text_button.clicked.connect(
            self._activate_text
        )

        self.token_edit.textChanged.connect(
            self._update_text_button
        )

        text_layout.addWidget(self.text_button)

        layout.addWidget(text_box)

        layout.addWidget(self._label(
            "Лицензия должна соответствовать вашему "
            "аккаунту и ранее сформированному запросу."
        ))

        close_button = QPushButton("Закрыть")
        close_button.setAutoDefault(False)
        close_button.clicked.connect(self.reject)

        layout.addWidget(close_button)

    @staticmethod
    def _label(text):
        label = QLabel(text)
        label.setWordWrap(True)
        label.setTextFormat(
            Qt.TextFormat.PlainText
        )
        return label

    def _select_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Выберите файл лицензии ARIS",
            "",
            "Лицензии ARIS (*.arislic)"
        )

        if not path:
            return

        self.selected_file = path
        self.file_edit.setText(path)
        self.file_edit.setToolTip(path)

        self.file_button.setEnabled(True)

    def _update_text_button(self):
        self.text_button.setEnabled(
            bool(
                self.token_edit.toPlainText().strip()
            )
        )

    def _activate_file(self):
        if not self.selected_file:
            return

        self._activate(
            lambda: activate_license_file(
                self.selected_file,
                self.profile_db_path
            )
        )

    def _activate_text(self):
        token = self.token_edit.toPlainText().strip()

        if not token:
            return

        self._activate(
            lambda: activate_license(
                token,
                self.profile_db_path
            )
        )

    def _show_error(self, error):
        message = QMessageBox(self)

        message.setIcon(
            QMessageBox.Icon.Warning
        )
        message.setWindowTitle(
            "Ошибка активации"
        )
        message.setTextFormat(
            Qt.TextFormat.PlainText
        )
        message.setText(str(error))

        message.setStandardButtons(
            QMessageBox.StandardButton.Ok
        )

        message.exec()

    def _activate(self, operation):
        self.file_button.setEnabled(False)
        self.text_button.setEnabled(False)

        try:
            result = check_subscription_status(
                self.profile_db_path
            )

            if result["status"] not in (
                TRIAL_ACTIVE,
                PAID_ACTIVE,
                FREE,
            ):
                raise ValueError(
                    "Активация недоступна. "
                    "Проверьте состояние подписки "
                    "и системное время."
                )

            item = operation()

        except Exception as error:
            self._show_error(error)

            self.file_button.setEnabled(
                bool(self.selected_file)
            )

            self._update_text_button()
            return

        expires = datetime.fromisoformat(
            item["expires_at"]
        ).astimezone()

        date_text = expires.strftime(
            "%d.%m.%Y %H:%M:%S"
        )

        message = (
            "Лицензия успешно активирована.\n\n"
            "Срок действия этой лицензии до:\n"
            + date_text
        )

        try:
            backup_path = backup_after_licensing_change(
                self.profile_db_path
            )

        except Exception as error:
            QMessageBox.warning(
                self,
                "Лицензия активирована",
                message
                + "\n\nНе удалось создать резервную копию.\n"
                "Повторная активация не требуется. "
                "Создайте резервную копию вручную.\n\n"
                + str(error)
            )

        else:
            if backup_path is not None:
                message += "\n\nРезервная копия создана."

            QMessageBox.information(
                self,
                "Лицензия активирована",
                message
            )

        self.accept()