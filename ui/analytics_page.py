from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QLabel,
    QSizePolicy,
)


class AnalyticsPage(QWidget):
    def __init__(self):
        super().__init__()

        layout = QVBoxLayout(self)
        layout.setSpacing(16)

        layout.addStretch()

        title = QLabel("Расширенная аналитика")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet(
            "font-size: 28px; font-weight: bold;"
        )

        status = QLabel("В разработке")
        status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        status.setStyleSheet(
            "font-size: 18px; color: #b8860b;"
        )

        description = QLabel(
            "В будущих версиях ARIS здесь появятся "
            "расширенные инструменты анализа продаж, "
            "закупок, прибыли и складских запасов."
        )
        description.setWordWrap(True)
        description.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )
        description.setFixedWidth(600)
        description.setSizePolicy(
            QSizePolicy.Policy.Fixed,
            QSizePolicy.Policy.Minimum
        )
        description.setMinimumHeight(60)
        description.setStyleSheet("font-size: 15px;")

        subscription = QLabel(
            "Расширенная аналитика будет доступна "
            "в рамках подписки ARIS."
        )
        subscription.setWordWrap(True)
        subscription.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )
        subscription.setStyleSheet(
            "font-size: 13px; color: #888888;"
        )
        subscription.setFixedWidth(600)
        subscription.setSizePolicy(
            QSizePolicy.Policy.Fixed,
            QSizePolicy.Policy.Minimum
        )
        subscription.setMinimumHeight(40)
        for widget in (
            title,
            status,
            description,
            subscription,
        ):
            layout.addWidget(
                widget,
                alignment=Qt.AlignmentFlag.AlignHCenter
            )

        layout.addStretch()