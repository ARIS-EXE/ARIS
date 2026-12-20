from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QFormLayout,
    QGroupBox,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QAbstractItemView,
)

from licensing.activation_manager import list_licenses
from licensing.license_format import parse_utc
from licensing.subscription_manager import (
    check_subscription_status,
    CLOCK_ROLLBACK,
    SUBSCRIPTION_ERROR,
)


class LicenseHistoryDialog(QDialog):

    def __init__(self, profile_db_path, parent=None):
        super().__init__(parent)

        self.profile_db_path = profile_db_path
        self.licenses = []

        self.setWindowTitle("История лицензий ARIS")
        self.setMinimumWidth(620)
        self.resize(760, 480)

        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        title = self._label("История лицензий ARIS")
        title.setStyleSheet(
            "font-size: 20px; font-weight: bold;"
        )
        layout.addWidget(title)

        self.count_label = self._label("")
        layout.addWidget(self.count_label)

        self.message_label = self._label("")
        layout.addWidget(self.message_label)

        self.table = QTableWidget(0, 3)

        self.table.setHorizontalHeaderLabels([
            "Дата выдачи",
            "Окончание",
            "Статус",
        ])

        self.table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )

        self.table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )

        self.table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )

        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)

        self.table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )

        layout.addWidget(self.table, 1)

        # Подробности выбранной лицензии
        details_box = QGroupBox("Сведения о лицензии")
        details_layout = QFormLayout(details_box)

        self.license_id_label = self._label("—")
        self.request_id_label = self._label("—")

        for label in (
            self.license_id_label,
            self.request_id_label,
        ):
            label.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextSelectableByMouse
            )

        details_layout.addRow(
            "ID лицензии:",
            self.license_id_label
        )

        details_layout.addRow(
            "ID запроса:",
            self.request_id_label
        )

        layout.addWidget(details_box)

        close_button = QPushButton("Закрыть")
        close_button.clicked.connect(self.accept)
        layout.addWidget(close_button)

        self.table.itemSelectionChanged.connect(
            self._show_details
        )

        self._load_history()

    @staticmethod
    def _label(text):
        label = QLabel(text)

        label.setTextFormat(
            Qt.TextFormat.PlainText
        )

        label.setWordWrap(True)
        return label

    @staticmethod
    def _format_date(value):
        return datetime.fromisoformat(
            value
        ).astimezone().strftime(
            "%d.%m.%Y %H:%M:%S"
        )

    def _load_history(self):
        result = check_subscription_status(
            self.profile_db_path
        )

        if result["status"] == SUBSCRIPTION_ERROR:
            raise ValueError(
                result["error"]
                or "Не удалось проверить историю лицензий"
            )

        self.licenses = list_licenses(
            self.profile_db_path
        )

        clock_error = (
            result["status"] == CLOCK_ROLLBACK
        )

        current_time = parse_utc(
            result["trial"]["checked_at"]
        )

        self.count_label.setText(
            f"Всего лицензий: {len(self.licenses)}"
        )

        if clock_error:
            self.message_label.setText(
                "Обнаружено некорректное системное время. "
                "Сроки действия лицензий не проверяются."
            )

        elif not self.licenses:
            self.message_label.setText(
                "Активированных лицензий пока нет."
            )

        else:
            self.message_label.setText(
                "Даты указаны по местному времени."
            )

        self.table.setRowCount(
            len(self.licenses)
        )

        for row, item in enumerate(self.licenses):

            if clock_error:
                status = "Не определён"

            elif parse_utc(item["issued_at"]) > current_time:
                status = "Ещё не действует"

            elif parse_utc(item["expires_at"]) <= current_time:
                status = "Истекла"

            else:
                status = "Действует"

            values = (
                self._format_date(item["issued_at"]),
                self._format_date(item["expires_at"]),
                status,
            )

            for column, value in enumerate(values):
                cell = QTableWidgetItem(value)

                cell.setTextAlignment(
                    Qt.AlignmentFlag.AlignCenter
                )

                self.table.setItem(
                    row, column, cell
                )

        if self.licenses:
            self.table.selectRow(0)

        self._show_details()

    def _show_details(self):
        row = self.table.currentRow()

        if not 0 <= row < len(self.licenses):
            self.license_id_label.setText("—")
            self.request_id_label.setText("—")
            return

        item = self.licenses[row]

        self.license_id_label.setText(
            item["license_id"]
        )

        self.request_id_label.setText(
            item["request_id"]
        )