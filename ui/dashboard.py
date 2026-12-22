from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QFrame,
)

from ui.chart_widgets import create_line_chart

from models.dashboard import (
    get_dashboard_months,
    get_last_12_months,
)

class Dashboard(QWidget):
    def __init__(self):
        super().__init__()
        self.selected_month_block = None
        self.setFocusPolicy(
            Qt.FocusPolicy.StrongFocus
        )
        main_layout = QVBoxLayout(self)
        data = get_dashboard_months()

        main_layout.addWidget(self._create_chart_frame())

        # Блоки последних 4 месяцев
        months_layout = QHBoxLayout()

        for month_data in data:
            month_name = self.get_month_name(
                month_data["month"]
            )

            month_title = (
                f"{month_name} "
                f"{month_data['year']}"
            )

            month_block = self.create_month_block(
                month_title,
                month_data
            )

            months_layout.addWidget(
                month_block
            )

        main_layout.addLayout(months_layout)

        main_layout.addStretch()

    def _create_chart_frame(self):
        chart_frame = QFrame()
        chart_frame.setFrameShape(QFrame.Shape.StyledPanel)
        chart_layout = QVBoxLayout(chart_frame)

        chart_title = QLabel(
            "Расходы и прибыль — последние 12 месяцев"
        )
        chart_title.setStyleSheet(
            "font-size: 16px; font-weight: bold;"
        )
        chart_layout.addWidget(chart_title)

        months_data = get_last_12_months()
        labels = [
            f"{item['month']:02d}.{str(item['year'])[-2:]}"
            for item in months_data
        ]
        series = [
            ("Расходы", [item["expenses"] for item in months_data]),
            ("Прибыль", [item["profit"] for item in months_data]),
        ]
        chart_layout.addWidget(
            create_line_chart(chart_frame, labels, series)
        )
        return chart_frame

    def get_month_name(self, month):
        months = [
            "Январь",
            "Февраль",
            "Март",
            "Апрель",
            "Май",
            "Июнь",
            "Июль",
            "Август",
            "Сентябрь",
            "Октябрь",
            "Ноябрь",
            "Декабрь",
        ]

        return months[month - 1]


    def create_month_block(self, title, data):
        frame = QFrame()
        frame.setFrameShape(QFrame.Shape.StyledPanel)
        frame.setCursor(Qt.CursorShape.PointingHandCursor)

        copy_lines = [
            title,
            f"Прибыль: {data['profit']}",
            f"Расходы: {data['expenses']}",
            f"В продаже: {data['in_stock']} шт.",
            f"Продано: {data['sold']} шт.",
            f"Куплено: {data['purchased']} шт.",
            f"Возвраты: {data['returned']} шт.",
        ]

        today_data = data.get("today")

        if today_data is not None:
            copy_lines.extend([
                "",
                "Сегодня:",
                f"Прибыль: {today_data['profit']}",
                f"Расходы: {today_data['expenses']}",
                f"В продаже: {today_data['in_stock']} шт.",
                f"Продано: {today_data['sold']} шт.",
                f"Куплено: {today_data['purchased']} шт.",
                f"Возвраты: {today_data['returned']} шт.",
            ])

        frame.setProperty("copy_text", "\n".join(copy_lines))
        frame.mousePressEvent = (
            lambda event, block=frame:
            self.select_month_block(block)
        )

        layout = QVBoxLayout(frame)

        header_layout = QHBoxLayout()

        title_label = QLabel(title)
        title_label.setStyleSheet(
            "font-size: 18px; font-weight: bold;"
        )
        header_layout.addWidget(title_label)

        if data.get("today") is not None:
            today_title = QLabel("Сегодня")
            today_title.setStyleSheet(
                "font-size: 13px; font-weight: bold;"
            )
            today_title.setAlignment(Qt.AlignmentFlag.AlignRight)
            header_layout.addWidget(today_title)

        layout.addLayout(header_layout)

        content_layout = QHBoxLayout()

        # Левая колонка — показатели за месяц.
        month_layout = QVBoxLayout()

        values = [
            ("Прибыль", str(data["profit"])),
            ("Расходы", str(data["expenses"])),
            ("В продаже", f"{data['in_stock']} шт."),
            ("Продано", f"{data['sold']} шт."),
            ("Куплено", f"{data['purchased']} шт."),
            ("Возвраты", f"{data['returned']} шт."),
        ]

        for name, value in values:
            row = QHBoxLayout()

            name_label = QLabel(name)
            value_label = QLabel(value)
            value_label.setStyleSheet("font-weight: bold;")

            row.addWidget(name_label)
            row.addStretch()
            row.addWidget(value_label)

            month_layout.addLayout(row)

        content_layout.addLayout(month_layout, 3)

        # Разделитель между месячными значениями и сегодняшними.
        if today_data is not None:
            separator = QFrame()
            separator.setFrameShape(QFrame.Shape.VLine)
            separator.setFrameShadow(QFrame.Shadow.Sunken)
            content_layout.addWidget(separator)

        # Правая колонка — показатели за сегодня.
        if today_data is not None:
            today_layout = QVBoxLayout()

            today_values = [
                str(today_data["profit"]),
                str(today_data["expenses"]),
                f"{today_data['in_stock']} шт.",
                f"{today_data['sold']} шт.",
                f"{today_data['purchased']} шт.",
                f"{today_data['returned']} шт.",
            ]

            for value in today_values:
                value_label = QLabel(value)
                value_label.setStyleSheet(
                    "font-weight: bold;"
                )
                value_label.setAlignment(Qt.AlignmentFlag.AlignRight)
                today_layout.addWidget(value_label)

            content_layout.addLayout(today_layout, 2)

        layout.addLayout(content_layout)
        layout.addStretch()

        return frame

    def select_month_block(self, block):
        if self.selected_month_block is not None:
            self.selected_month_block.setStyleSheet("")

        self.selected_month_block = block

        block.setStyleSheet("""
            QFrame {
                background-color: #F0F6FC;
                border: 1px solid #B8D4F0;
                border-radius: 8px;
            }
            QLabel {
                background-color: transparent;
                border: none;
            }
        """)

        self.setFocus()

    def keyPressEvent(self, event):
        if (
            event.key() == Qt.Key.Key_C
            and event.modifiers()
            & Qt.KeyboardModifier.ControlModifier
        ):
            block = self.selected_month_block

            if block is not None:
                QApplication.clipboard().setText(
                    block.property("copy_text")
                )
                event.accept()
                return

        super().keyPressEvent(event)
    def refresh(self):
        self.selected_month_block = None
        # Полностью удаляем старое содержимое,
        # включая вложенные layouts.
        def clear_layout(layout):
            while layout.count():
                item = layout.takeAt(0)

                widget = item.widget()

                if widget is not None:
                    widget.deleteLater()

                child_layout = item.layout()

                if child_layout is not None:
                    clear_layout(child_layout)

        main_layout = self.layout()

        clear_layout(main_layout)

        # Загружаем свежие данные
        data = get_dashboard_months()

        main_layout.addWidget(self._create_chart_frame())

        # Блоки последних 4 месяцев
        months_layout = QHBoxLayout()

        for month_data in data:
            month_name = self.get_month_name(
                month_data["month"]
            )

            month_title = (
                f"{month_name} "
                f"{month_data['year']}"
            )

            month_block = self.create_month_block(
                month_title,
                month_data
            )

            months_layout.addWidget(
                month_block
            )

        main_layout.addLayout(months_layout)

        main_layout.addStretch()