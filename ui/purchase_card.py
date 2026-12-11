from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QComboBox,
    QFormLayout,
    QGridLayout,
    QSizePolicy,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QSpinBox,
    QDateEdit,
    QPushButton,
    QMessageBox,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QMenu,
    QApplication,
    QDialog
)
from pathlib import Path
from PySide6.QtGui import QPixmap

from app_paths import IMAGE_DIR
from PySide6.QtCore import QDate, Qt
from database.database import get_connection
from models.purchase import (
    create_purchase_multi,
    update_purchase,
    get_unlinked_instances,
)
from models.distribution import KEEP, MANUAL
from models.purchase_distribution import (
    get_purchase_distribution
)
from ui.purchase_distribution_settings import (
    DISTRIBUTION_OPTIONS,
    get_purchase_distribution_defaults,
)
from ui.context_menus import (
    add_open_product_action,
    add_open_instance_action,
    add_sell_instance_action,
    add_write_off_action,
    add_open_sale_action
)

class PurchaseCard(QWidget):

    def __init__(
        self,
        main_window,
        purchase_id=None,
        read_only=False
    ):
        super().__init__()

        self.main_window = main_window
        self.purchase_saved = False
        self.purchase_id = purchase_id
        self.read_only = read_only
        self._manual_prepared = False
        self._distribution_valid = False
        layout = QVBoxLayout()

        # ============================================================
        # Товары в закупке
        # ============================================================


        self.items_table = QTableWidget()
        self.items_table.setColumnCount(6)

        self.items_table.installEventFilter(self)
        self.items_table.setHorizontalHeaderLabels([
            "Товар",
            "Количество",
            "Цена закупки",
            "Доставка",
            "Себестоимость",
            "Прибыль"
        ])

        self.items_table.horizontalHeader().setSectionResizeMode(
            0,
            QHeaderView.ResizeMode.Stretch
        )


        for column in (1, 2, 3, 4, 5):
            self.items_table.horizontalHeader().setSectionResizeMode(
                column,
                QHeaderView.ResizeMode.ResizeToContents
            )

        # Поля таблицы только для просмотра
        self.items_table.setEditTriggers(
            QTableWidget.EditTrigger.NoEditTriggers
        )

        self.items_table.setContextMenuPolicy(
            Qt.ContextMenuPolicy.CustomContextMenu
        )

        self.items_table.customContextMenuRequested.connect(
            self.show_context_menu
        )

        layout.addWidget(
            self.items_table,
            1
        )
        self.totals_widget = QWidget()
        self.totals_widget.setFixedHeight(
            self.fontMetrics().height() + 14
        )

        self.totals_viewport = QWidget(self.totals_widget)
        self.total_labels = []

        for column in range(self.items_table.columnCount()):
            label = QLabel(
                "Итого:" if column == 0 else "0",
                self.totals_viewport
            )

            label.setStyleSheet("font-weight: bold;")
            label.setContentsMargins(4, 0, 4, 0)

            label.setAlignment(
                (Qt.AlignmentFlag.AlignLeft if column == 0
                 else Qt.AlignmentFlag.AlignRight)
                | Qt.AlignmentFlag.AlignVCenter
            )

            self.total_labels.append(label)

        layout.addWidget(self.totals_widget)

        header = self.items_table.horizontalHeader()

        header.sectionResized.connect(
            self.sync_totals_columns
        )

        header.geometriesChanged.connect(
            self.sync_totals_columns
        )

        self.items_table.horizontalScrollBar().valueChanged.connect(
            self.sync_totals_columns
        )

        self.items_table.viewport().installEventFilter(self)

        self.sync_totals_columns()
        # ============================================================
        # Основная рабочая область
        # ============================================================

        main_area = QHBoxLayout()
        main_area.setSpacing(12)

        # ============================================================
        # Левая часть — поиск товара
        # ============================================================

        left_area = QVBoxLayout()

        self.product_search = QLineEdit()

        self.product_search.setPlaceholderText(
            "Поиск товара..."
        )

        self.product_search.textChanged.connect(
            self.update_product_list
        )

        left_area.addWidget(
            self.product_search
        )

        self.product_list = QListWidget()

        self.product_list.doubleClicked.connect(
            self.add_product_from_double_click
        )

        self.product_list.setContextMenuPolicy(
            Qt.ContextMenuPolicy.CustomContextMenu
        )

        self.product_list.customContextMenuRequested.connect(
            self.show_product_list_context_menu
        )

        self.product_list.currentItemChanged.connect(
            self.update_product_image
        )

        self.product_list.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Ignored
        )

        left_area.addWidget(
            self.product_list,
            1
        )

        main_area.addLayout(
            left_area,
            4
        )

        # ============================================================
        # Центральная часть — параметры закупки
        # ============================================================

        controls_layout = QGridLayout()

        controls_layout.setHorizontalSpacing(8)
        controls_layout.setVerticalSpacing(5)

        controls_layout.setColumnStretch(0, 1)
        controls_layout.setColumnStretch(1, 1)

        controls_layout.setAlignment(
            Qt.AlignmentFlag.AlignTop
        )

        # ------------------------------------------------------------
        # Дата закупки
        # ------------------------------------------------------------

        self.purchase_date = QDateEdit()

        self.purchase_date.setDate(
            QDate.currentDate()
        )

        self.purchase_date.setCalendarPopup(True)

        controls_layout.addWidget(
            QLabel("Дата закупки:"),
            0,
            0
        )

        controls_layout.addWidget(
            self.purchase_date,
            0,
            1
        )

        # ------------------------------------------------------------
        # Закупочная стоимость
        # ------------------------------------------------------------

        self.total_purchase_price = QSpinBox()

        self.total_purchase_price.setRange(
            0,
            100_000_000
        )

        self.total_purchase_price.setSpecialValueText(" ")

        controls_layout.addWidget(
            QLabel("Стоимость товара:"),
            1,
            0
        )

        controls_layout.addWidget(
            self.total_purchase_price,
            1,
            1
        )

        self.price_distribution_combo = QComboBox()

        self.price_distribution_balance = QLabel(
            "Осталось распределить: 0"
        )

        self.price_distribution_balance.setWordWrap(True)

        controls_layout.addWidget(
            self.price_distribution_balance,
            2,
            0
        )

        controls_layout.addWidget(
            self.price_distribution_combo,
            2,
            1
        )

        # ------------------------------------------------------------
        # Закупочная доставка
        # ------------------------------------------------------------

        self.total_shipping = QSpinBox()

        self.total_shipping.setRange(
            0,
            100_000_000
        )

        self.total_shipping.setSpecialValueText(" ")

        controls_layout.addWidget(
            QLabel("Доставка:"),
            3,
            0
        )

        controls_layout.addWidget(
            self.total_shipping,
            3,
            1
        )

        self.shipping_distribution_combo = QComboBox()

        self.shipping_distribution_balance = QLabel(
            "Осталось распределить: 0"
        )

        self.shipping_distribution_balance.setWordWrap(True)

        controls_layout.addWidget(
            self.shipping_distribution_balance,
            4,
            0
        )

        controls_layout.addWidget(
            self.shipping_distribution_combo,
            4,
            1
        )

        self.configure_distribution_options()

        # ------------------------------------------------------------
        # Добавление товара и количество
        # ------------------------------------------------------------

        self.add_button = QPushButton(
            "Добавить товар"
        )

        self.add_button.clicked.connect(
            self.add_product
        )

        controls_layout.addWidget(
            self.add_button,
            5,
            0
        )

        count_layout = QHBoxLayout()

        count_layout.addWidget(
            QLabel("Количество:")
        )

        self.count = QSpinBox()

        self.count.setRange(
            1,
            10000
        )

        count_layout.addWidget(
            self.count,
            1
        )

        controls_layout.addLayout(
            count_layout,
            5,
            1
        )

        # ------------------------------------------------------------
        # Новый товар и существующий экземпляр
        # ------------------------------------------------------------

        self.new_product_button = QPushButton(
            "+ Новый товар"
        )

        self.new_product_button.clicked.connect(
            self.main_window.open_new_product
        )

        self.add_existing_instance_button = QPushButton(
            "Добавить существующий\nэкземпляр"
        )

        self.add_existing_instance_button.clicked.connect(
            self.add_existing_instance
        )

        row_height = max(
            self.new_product_button.sizeHint().height(),
            self.add_existing_instance_button.sizeHint().height()
        )

        self.new_product_button.setMinimumHeight(
            row_height
        )

        self.add_existing_instance_button.setMinimumHeight(
            row_height
        )

        controls_layout.addWidget(
            self.new_product_button,
            6,
            0
        )

        controls_layout.addWidget(
            self.add_existing_instance_button,
            6,
            1
        )

        # ------------------------------------------------------------
        # Сохранение
        # ------------------------------------------------------------

        self.save_button = QPushButton(
            "Сохранить закупку"
        )

        self.save_button.clicked.connect(
            self.save_purchase
        )

        self.save_close_button = QPushButton(
            "Сохранить и закрыть"
        )

        self.save_close_button.clicked.connect(
            self.save_purchase_and_close
        )

        controls_layout.addWidget(
            self.save_button,
            7,
            0
        )

        controls_layout.addWidget(
            self.save_close_button,
            7,
            1
        )

        main_area.addLayout(
            controls_layout,
            3
        )

        # ============================================================
        # Правая часть — фото товара
        # ============================================================

        self.product_image = QLabel()
        self.product_image_pixmap = QPixmap()
        self.product_image.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )

        self.product_image.setText(
            "Фото товара"
        )

        self.product_image.setMinimumWidth(
            200
        )
        self.product_image.setSizePolicy(
            QSizePolicy.Policy.Ignored,
            QSizePolicy.Policy.Ignored
        )
        main_area.addWidget(
            self.product_image,
            2
        )
        self.items_table.currentCellChanged.connect(
            self.update_table_product_image
        )

        self.items_table.cellClicked.connect(
            self.update_table_product_image
        )

        self.product_list.itemClicked.connect(
            self.update_product_image
        )
        # ============================================================
        # Добавляем рабочую область
        # ============================================================

        layout.addLayout(
            main_area,
            0
        )

        # ============================================================
        # Загрузка товаров
        # ============================================================

        self.load_products()
        self.setLayout(layout)

        if self.purchase_id is not None:
            self.load_purchase(self.purchase_id)

        if self.read_only:
            self.set_read_only_mode()
        self.total_purchase_price.valueChanged.connect(
            self.refresh_distribution_preview
        )

        self.total_shipping.valueChanged.connect(
            self.refresh_distribution_preview
        )

        self.price_distribution_combo.currentIndexChanged.connect(
            self.refresh_distribution_preview
        )

        self.shipping_distribution_combo.currentIndexChanged.connect(
            self.refresh_distribution_preview
        )

        self.items_table.itemChanged.connect(
            self.on_manual_amount_changed
        )

        self.refresh_distribution_preview()

    def eventFilter(self, obj, event):
        if (
            obj is self.items_table.viewport()
            and event.type() == event.Type.Resize
        ):
            self.sync_totals_columns()
        if (
            obj is self.items_table
            and event.type() == event.Type.KeyPress
            and event.key() == Qt.Key_C
            and event.modifiers() & Qt.KeyboardModifier.ControlModifier
        ):
            row = self.items_table.currentRow()

            if row < 0:
                return True

            values = []

            for column in range(self.items_table.columnCount()):
                item = self.items_table.item(row, column)
                values.append(item.text() if item else "")

            QApplication.clipboard().setText(
                "\t".join(values)
            )

            return True

        return super().eventFilter(obj, event)

    def configure_distribution_options(self):

        for combo in (
            self.price_distribution_combo,
            self.shipping_distribution_combo,
        ):
            combo.clear()

            if self.purchase_id is not None:
                combo.addItem(
                    "Не перераспределять",
                    KEEP
                )

            for label, method in DISTRIBUTION_OPTIONS:
                combo.addItem(label, method)

        if self.purchase_id is None:

            price, shipping = (
                get_purchase_distribution_defaults()
            )

        else:

            price = KEEP
            shipping = KEEP

        self.price_distribution_combo.setCurrentIndex(
            self.price_distribution_combo.findData(price)
        )

        self.shipping_distribution_combo.setCurrentIndex(
            self.shipping_distribution_combo.findData(shipping)
        )

    def set_read_only_mode(self):
        self.items_table.setEditTriggers(
            QTableWidget.EditTrigger.NoEditTriggers
        )
        self.purchase_date.setEnabled(False)
        self.total_purchase_price.setEnabled(False)
        self.total_shipping.setEnabled(False)
        self.price_distribution_combo.setEnabled(False)
        self.shipping_distribution_combo.setEnabled(False)
        self.product_search.setEnabled(False)
        self.product_list.setEnabled(False)
        self.count.setEnabled(False)

        self.new_product_button.setEnabled(False)
        self.add_button.setEnabled(False)
        self.add_existing_instance_button.setEnabled(False)
        self.save_button.setEnabled(False)
        self.save_close_button.setEnabled(False)

    def load_products(self):
        connection = get_connection()

        try:
            cursor = connection.execute(
                """
                SELECT
                    id,
                    barcode,
                    manufacturer,
                    part_number,
                    name,
                    image_path
                FROM products
                WHERE deleted = 0
                ORDER BY manufacturer, name
                """
            )

            products = cursor.fetchall()

        finally:
            connection.close()

        self.all_products = products

        self.update_product_list()

    def update_product_list(self):
        search_text = (
            self.product_search.text()
            .strip()
            .lower()
        )

        self.product_list.clear()

        # Пока ничего не ищем — список пустой
        if not search_text:
            return

        search_words = search_text.split()

        for product in self.all_products:
            product_id = product[0]
            barcode = product[1] or ""
            manufacturer = product[2] or ""
            part_number = product[3] or ""
            name = product[4] or ""
            image_path = product[5] or ""

            search_fields = [
                barcode.lower(),
                manufacturer.lower(),
                part_number.lower(),
                name.lower()
            ]

            # Каждое введённое слово должно
            # найтись хотя бы в одном из полей
            if not all(
                any(
                    word in field
                    for field in search_fields
                )
                for word in search_words
            ):
                continue

            text = " | ".join(
                part
                for part in [
                    manufacturer,
                    part_number,
                    name
                ]
                if part
            )

            if barcode:
                text = f"{text} | ШК: {barcode}"

            item = QListWidgetItem(text)

            item.setData(
                1000,
                product_id
            )
            item.setData(
                1001,
                image_path
            )
            self.product_list.addItem(item)

    def update_product_image(self, current, previous=None):
        if current is None:
            self.product_image_pixmap = QPixmap()
            self.product_image.clear()
            self.product_image.setText("Фото товара")
            return

        self.show_product_image(current.data(1001))

    def update_table_product_image(self, row, column, *args):
        product_item = (
            self.items_table.item(row, 0)
            if row >= 0
            else None
        )

        if product_item is None:
            self.update_product_image(None)
            return

        product_id = product_item.data(1000)
        instance_id = product_item.data(Qt.UserRole + 1)

        connection = get_connection()

        try:
            if product_id is not None:
                result = connection.execute(
                    """
                    SELECT image_path
                    FROM products
                    WHERE id = ?
                    """,
                    (product_id,)
                ).fetchone()

            elif instance_id is not None:
                result = connection.execute(
                    """
                    SELECT p.image_path
                    FROM instances i
                    JOIN products p ON p.id = i.product_id
                    WHERE i.id = ?
                    """,
                    (instance_id,)
                ).fetchone()

            else:
                result = None

        finally:
            connection.close()

        self.show_product_image(
            result[0] if result else None
        )

    def show_product_image(self, image_filename):

        if not image_filename:
            self.product_image_pixmap = QPixmap()

            self.product_image.clear()
            self.product_image.setText(
                "Фото отсутствует"
            )
            return

        image_path = IMAGE_DIR / image_filename

        if not image_path.exists():
            self.product_image_pixmap = QPixmap()

            self.product_image.clear()
            self.product_image.setText(
                "Фото отсутствует"
            )
            return

        pixmap = QPixmap(
            str(image_path)
        )

        if pixmap.isNull():
            self.product_image_pixmap = QPixmap()

            self.product_image.clear()
            self.product_image.setText(
                "Фото отсутствует"
            )
            return

        self.product_image_pixmap = pixmap

        self.update_product_image_size()

    def update_product_image_size(self):
        if self.product_image_pixmap.isNull():
            return

        scaled_pixmap = self.product_image_pixmap.scaled(
            self.product_image.size(),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation
        )

        self.product_image.setPixmap(
            scaled_pixmap
        )

    def resizeEvent(self, event):
        super().resizeEvent(event)

        self.update_product_image_size()

    def add_product_from_double_click(self, index):
        self.add_product()

    def add_product(self):
        selected_item = self.product_list.currentItem()

        if selected_item is None:
            QMessageBox.warning(
                self,
                "Ошибка",
                "Выберите товар."
            )
            return

        product_id = selected_item.data(1000)
        product_text = selected_item.text()

        count = self.count.value()

        # Проверяем, есть ли этот товар уже в таблице
        for row in range(
            self.items_table.rowCount()
        ):
            product_item = self.items_table.item(
                row,
                0
            )

            count_item = self.items_table.item(
                row,
                1
            )

            if product_item is None:
                continue

            existing_product_id = product_item.data(
                1000
            )

            if (
                product_item.data(Qt.UserRole + 1) is None
                and product_item.data(1002) is None
                and existing_product_id == product_id
            ):
                current_count = int(
                    count_item.text()
                )

                count_item.setText(
                    str(current_count + count)
                )

                self.refresh_distribution_preview()
                self.count.setValue(1)
                return

        # Если товара ещё нет — добавляем новую строку
        row = self.items_table.rowCount()

        self.items_table.insertRow(
            row
        )

        product_item = QTableWidgetItem(
            product_text
        )

        product_item.setData(
            1000,
            product_id
        )

        count_item = QTableWidgetItem(
            str(count)
        )
        count_item.setTextAlignment(
            Qt.AlignmentFlag.AlignRight
            | Qt.AlignmentFlag.AlignVCenter
        )
        self.items_table.setItem(
            row,
            0,
            product_item
        )

        self.items_table.setItem(
            row,
            1,
            count_item
        )
        self.refresh_distribution_preview()
        self.count.setValue(1)

    def add_instance_to_purchase(self, instance_id):
        from models.instance import get_instance

        instance = get_instance(instance_id)

        if instance is None or instance[9]:
            QMessageBox.warning(
                self,
                "Ошибка",
                "Экземпляр не найден или удалён."
            )
            return

        for row in range(self.items_table.rowCount()):
            product_item = self.items_table.item(row, 0)

            if (
                product_item is not None
                and product_item.data(Qt.UserRole + 1) == instance_id
            ):
                QMessageBox.information(
                    self,
                    "Уже добавлен",
                    "Этот экземпляр уже добавлен в закупку."
                )
                return

        internal_number = instance[1]
        product_id = instance[2]

        connection = get_connection()

        try:
            cursor = connection.execute(
                """
                SELECT manufacturer, part_number, name
                FROM products
                WHERE id = ? AND deleted = 0
                """,
                (product_id,)
            )
            product = cursor.fetchone()
        finally:
            connection.close()

        if product is None:
            QMessageBox.warning(
                self,
                "Ошибка",
                "Не удалось найти товар этого экземпляра."
            )
            return

        product_name = " ".join(
            str(value)
            for value in product
            if value is not None and str(value).strip()
        )

        row = self.items_table.rowCount()
        self.items_table.insertRow(row)

        product_item = QTableWidgetItem(
            f"Экземпляр № {internal_number} — {product_name}"
        )
        product_item.setData(Qt.UserRole + 1, instance_id)
        product_item.setData(Qt.UserRole, None)

        count_item = QTableWidgetItem("1")
        count_item.setTextAlignment(
            Qt.AlignmentFlag.AlignRight
            | Qt.AlignmentFlag.AlignVCenter
        )
        self.items_table.setItem(row, 0, product_item)
        self.items_table.setItem(row, 1, count_item)
        self.refresh_distribution_preview()

    def add_existing_instance(self):
        instances = get_unlinked_instances()

        if not instances:
            QMessageBox.information(
                self,
                "Нет экземпляров",
                "Нет экземпляров, не включённых в другие закупки."
            )
            return

        dialog = QDialog(self)
        dialog.setWindowTitle("Выбрать существующий экземпляр")
        dialog.resize(600, 400)

        dialog_layout = QVBoxLayout(dialog)

        instance_list = QListWidget(dialog)

        for instance in instances:
            (
                instance_id,
                internal_number,
                manufacturer,
                part_number,
                name,
            ) = instance

            product_name = " ".join(
                str(value)
                for value in (
                    manufacturer,
                    part_number,
                    name,
                )
                if value
            )

            item = QListWidgetItem(
                f"№ {internal_number} — {product_name}"
            )

            item.setData(Qt.UserRole, instance_id)
            instance_list.addItem(item)

        dialog_layout.addWidget(instance_list)

        buttons_layout = QHBoxLayout()

        select_button = QPushButton("Выбрать")
        cancel_button = QPushButton("Отмена")

        buttons_layout.addWidget(select_button)
        buttons_layout.addWidget(cancel_button)

        dialog_layout.addLayout(buttons_layout)

        select_button.clicked.connect(dialog.accept)
        cancel_button.clicked.connect(dialog.reject)
        instance_list.itemDoubleClicked.connect(
            lambda item: dialog.accept()
        )

        if dialog.exec() != QDialog.Accepted:
            return

        selected_item = instance_list.currentItem()

        if selected_item is None:
            QMessageBox.warning(
                self,
                "Выбор не сделан",
                "Выберите экземпляр из списка."
            )
            return

        instance_id = selected_item.data(Qt.UserRole)

        for row in range(self.items_table.rowCount()):
            product_item = self.items_table.item(row, 0)

            if (
                product_item is not None
                and product_item.data(Qt.UserRole + 1) == instance_id
            ):
                QMessageBox.information(
                    self,
                    "Уже добавлен",
                    "Этот экземпляр уже добавлен в закупку."
                )
                return

        row = self.items_table.rowCount()
        self.items_table.insertRow(row)

        product_item = QTableWidgetItem(selected_item.text())
        product_item.setData(Qt.UserRole + 1, instance_id)
        product_item.setData(Qt.UserRole, None)

        count_item = QTableWidgetItem("1")
        count_item.setTextAlignment(
            Qt.AlignmentFlag.AlignRight
            | Qt.AlignmentFlag.AlignVCenter
        )
        self.items_table.setItem(row, 0, product_item)
        self.items_table.setItem(row, 1, count_item)
        self.refresh_distribution_preview()

    def sync_totals_columns(self, *_):
        viewport = self.items_table.viewport().geometry()
        height = self.totals_widget.height()

        self.totals_viewport.setGeometry(
            viewport.x(),
            0,
            viewport.width(),
            height
        )

        header = self.items_table.horizontalHeader()

        for column, label in enumerate(self.total_labels):
            label.setGeometry(
                header.sectionViewportPosition(column),
                0,
                header.sectionSize(column),
                height
            )

    def update_table_totals(self):
        for column in range(
            1,
            self.items_table.columnCount()
        ):
            total = 0

            for row in range(self.items_table.rowCount()):
                item = self.items_table.item(row, column)

                if item is None:
                    continue

                value = item.text().replace(",", "").strip()

                if value:
                    total += int(value)

            self.total_labels[column].setText(
                f"{total:,}"
            )

    def show_context_menu(self, position):
        item = self.items_table.itemAt(position)

        if item is None:
            return

        row = item.row()

        product_item = self.items_table.item(row, 0)

        if product_item is None:
            return

        existing_instance_id = product_item.data(
            Qt.UserRole + 1
        )

        product_id = product_item.data(1000)
        listed_date = None
        instance_status = None

        # Для существующего экземпляра получаем данные из БД
        if existing_instance_id is not None:
            connection = get_connection()

            try:
                result = connection.execute(
                    """
                    SELECT product_id, listed_date, status
                    FROM instances
                    WHERE id = ?
                      AND deleted = 0
                    """,
                    (existing_instance_id,)
                ).fetchone()

                if result is None:
                    QMessageBox.warning(
                        self,
                        "Ошибка",
                        "Экземпляр не найден или удалён."
                    )
                    return

                product_id, listed_date, instance_status = result

            finally:
                connection.close()

        if not product_id:
            return

        menu = QMenu(self)

        add_open_product_action(
            menu,
            self.main_window,
            product_id
        )

        if existing_instance_id is not None:
            add_open_instance_action(
                menu,
                self.main_window,
                existing_instance_id
            )
        if existing_instance_id is not None:
            menu.addSeparator()

            add_sell_instance_action(
                menu,
                self.main_window,
                existing_instance_id,
                instance_status
            )

            add_open_sale_action(
                menu,
                self.main_window,
                existing_instance_id,
                instance_status
            )
            add_write_off_action(
                menu=menu,
                parent=self,
                instance_id=existing_instance_id,
                status=instance_status,
                on_success=lambda: self.main_window.refresh_current_tab(
                    self.main_window.tabs.indexOf(self)
                )
            )
        delete_row_action = None

        if not self.read_only:
            menu.addSeparator()

            delete_row_action = menu.addAction(
                "Удалить строку из документа"
            )

        action = menu.exec(
            self.items_table.mapToGlobal(position)
        )

        if (
            delete_row_action is not None
            and action == delete_row_action
        ):
            self.items_table.removeRow(row)
            self.refresh_distribution_preview()

    def load_purchase(self, purchase_id):

        self._manual_prepared = False

        self._loading_purchase = True

        try:
            self._load_purchase(purchase_id)

        finally:
            self._loading_purchase = False

        self.refresh_distribution_preview()

    def _load_purchase(self, purchase_id):
        from models.purchase import get_purchases, get_purchase_items

        purchase = None

        for item in get_purchases():
            if item[0] == purchase_id:
                purchase = item
                break

        if purchase is None:
            QMessageBox.warning(
                self,
                "Ошибка",
                "Закупка не найдена."
            )
            return

        (
            purchase_id,
            purchase_number,
            purchase_date,
            total_purchase_price,
            total_shipping
        ) = purchase

        self.purchase_date.setDate(
            QDate.fromString(
                purchase_date,
                "yyyy-MM-dd"
            )
        )

        self.total_purchase_price.setValue(
            total_purchase_price
        )

        self.total_shipping.setValue(
            total_shipping
        )

        self.items_table.setRowCount(0)

        purchase_items = get_purchase_items(purchase_id)

        products_count = {}

        for item in purchase_items:
            (
                purchase_item_id,
                instance_id,
                internal_number,
                product_id,
                manufacturer,
                part_number,
                name,
                allocated_price,
                allocated_shipping,
                status,
                listed_date,
                write_off_comment,
                sale_profit,
            ) = item

            row = self.items_table.rowCount()
            self.items_table.insertRow(row)

            product_name = " | ".join(
                part for part in (
                    manufacturer,
                    part_number,
                    name
                ) if part
            )

            product_item = QTableWidgetItem(
                f"Экземпляр № {internal_number} — {product_name}"
            )
            product_item.setData(
                Qt.UserRole + 1,
                instance_id
            )
            product_item.setData(
                1000,
                product_id
            )

            count_item = QTableWidgetItem("1")
            count_item.setTextAlignment(
                Qt.AlignmentFlag.AlignRight
                | Qt.AlignmentFlag.AlignVCenter
            )
            price = allocated_price or 0
            shipping = allocated_shipping or 0

            values = (
                price,
                shipping,
                price + shipping,
                sale_profit
            )

            self.items_table.setItem(row, 0, product_item)
            self.items_table.setItem(row, 1, count_item)

            for column, value in enumerate(values, start=2):
                cell = QTableWidgetItem(
                    "" if value is None else f"{value:,.0f}"
                )

                cell.setTextAlignment(
                    Qt.AlignmentFlag.AlignRight
                    | Qt.AlignmentFlag.AlignVCenter
                )

                self.items_table.setItem(
                    row,
                    column,
                    cell
                )
            if sale_profit is not None:
                row_color = (
                    QColor(220, 245, 220)
                    if sale_profit > 0
                    else QColor(255, 225, 225)
                )

                for column in range(
                    self.items_table.columnCount()
                ):
                    item_cell = self.items_table.item(
                        row,
                        column
                    )

                    if item_cell is not None:
                        item_cell.setBackground(row_color)
            if status == "in_stock" and listed_date:
                yellow = QColor("#FFF2CC")

                for column in range(self.items_table.columnCount()):
                    item_cell = self.items_table.item(row, column)

                    if item_cell is not None:
                        item_cell.setBackground(yellow)
        self.update_table_totals()
        self.purchase_saved = True

        self.product_search.clear()
        self.product_list.clear()

        self.product_image_pixmap = QPixmap()
        self.product_image.clear()
        self.product_image.setText("Фото товара")

        self.product_search.setEnabled(True)
        self.product_list.setEnabled(True)
        self.count.setEnabled(True)
        self.new_product_button.setEnabled(True)
        self.add_button.setEnabled(True)
        self.add_existing_instance_button.setEnabled(True)
        self.save_button.setEnabled(True)
        self.purchase_date.setEnabled(True)
        self.total_purchase_price.setEnabled(True)
        self.total_shipping.setEnabled(True)
        self.configure_distribution_options()

        self.price_distribution_combo.setEnabled(True)
        self.shipping_distribution_combo.setEnabled(True)
        self.save_button.setText("Сохранить изменения")
        self.update_table_totals()
        if self.read_only:
            self.set_read_only_mode()
            self.save_button.setEnabled(False)
            self.save_close_button.setEnabled(False)

    def update_distribution_balance(
        self,
        label,
        total,
        amounts
    ):
        distributed = sum(
            value for value in amounts
            if value is not None
        )

        balance = total - distributed

        if balance < 0:
            text = (
                f"Превышение суммы: {abs(balance):,}"
            )
        else:
            text = (
                f"Осталось распределить: {balance:,}"
            )

        incomplete = any(
            value is None for value in amounts
        )

        if incomplete:
            text += " (не завершено)"

        label.setText(text)

        if balance != 0 or incomplete:
            label.setStyleSheet(
                "color: red;"
            )
        else:
            label.setStyleSheet("")

    def refresh_distribution_preview(self, *_):

        if (
            self.read_only
            or getattr(self, "_loading_purchase", False)
        ):
            return

        previous_state = self.items_table.blockSignals(True)

        try:

            self.update_temporary_instance_numbers()

            self._refresh_distribution_preview()

            self.update_manual_edit_flags()

        finally:

            self.items_table.blockSignals(previous_state)

        self.update_distribution_buttons()

    def _refresh_distribution_preview(self, *_):
        self._distribution_valid = False
        if (
            self.read_only
            or getattr(self, "_loading_purchase", False)
        ):
            return

        row_order = self.get_distribution_row_order()

        if not row_order:

            self.update_distribution_balance(
                self.price_distribution_balance,
                self.total_purchase_price.value(),
                []
            )

            self.update_distribution_balance(
                self.shipping_distribution_balance,
                self.total_shipping.value(),
                []
            )

            self.update_table_totals()
            return

        items = [
            {
                "product_id": product_id,
                "count": 1
            }
            for product_id, instance_id in row_order
            if instance_id is None
        ]

        existing_instance_ids = [
            instance_id
            for _, instance_id in row_order
            if instance_id is not None
        ]

        connection = get_connection()

        try:
            allocations = get_purchase_distribution(
                connection,
                items,
                existing_instance_ids,
                self.total_purchase_price.value(),
                self.total_shipping.value(),
                self.price_distribution_combo.currentData(),
                self.shipping_distribution_combo.currentData(),
                row_order=row_order,
                purchase_id=self.purchase_id,
                preview=True,
                **self.get_manual_distribution_values()
            )

        except Exception as error:

            self.price_distribution_balance.setText(
                "Ошибка расчёта"
            )

            self.shipping_distribution_balance.setText(
                "Ошибка расчёта"
            )

            for label in (
                self.price_distribution_balance,
                self.shipping_distribution_balance,
            ):
                label.setStyleSheet("color: red;")
                label.setToolTip(str(error))

            return

        finally:
            connection.close()

        offset = 0

        for row in range(self.items_table.rowCount()):

            product_item = self.items_table.item(row, 0)
            count_item = self.items_table.item(row, 1)

            if product_item is None or count_item is None:
                continue

            count = int(count_item.text())

            instance_id = product_item.data(
                Qt.UserRole + 1
            )

            if instance_id is not None:
                count = 1

            row_allocations = allocations[
                offset:offset + count
            ]

            offset += count

            prices = [
                price for price, _ in row_allocations
            ]

            shipping = [
                ship for _, ship in row_allocations
            ]

            price = (
                sum(prices)
                if all(v is not None for v in prices)
                else None
            )

            ship = (
                sum(shipping)
                if all(v is not None for v in shipping)
                else None
            )

            cost = (
                price + ship
                if price is not None and ship is not None
                else None
            )

            for column, value in enumerate(
                (price, ship, cost),
                start=2
            ):

                cell = self.items_table.item(
                    row,
                    column
                )

                if cell is None:
                    cell = QTableWidgetItem()

                    cell.setTextAlignment(
                        Qt.AlignmentFlag.AlignRight
                        | Qt.AlignmentFlag.AlignVCenter
                    )

                    self.items_table.setItem(
                        row,
                        column,
                        cell
                    )

                cell.setText(
                    "" if value is None else f"{value:,}"
                )

        self.update_distribution_balance(
            self.price_distribution_balance,
            self.total_purchase_price.value(),
            [price for price, _ in allocations]
        )

        self.update_distribution_balance(
            self.shipping_distribution_balance,
            self.total_shipping.value(),
            [ship for _, ship in allocations]
        )

        for label in (
            self.price_distribution_balance,
            self.shipping_distribution_balance,
        ):
            label.setToolTip("")

        prices = [
            price for price, _ in allocations
        ]

        shipping = [
            ship for _, ship in allocations
        ]

        self._distribution_valid = (
            bool(allocations)
            and all(v is not None for v in prices)
            and all(v is not None for v in shipping)
            and sum(prices) == self.total_purchase_price.value()
            and sum(shipping) == self.total_shipping.value()
        )

        self.update_table_totals()

    def is_manual_distribution(self):
        return (
            self.price_distribution_combo.currentData() == MANUAL
            or
            self.shipping_distribution_combo.currentData() == MANUAL
        )

    def is_manual_distribution_prepared(self):
        if not self._manual_prepared:
            return False

        for row in range(self.items_table.rowCount()):
            product_item = self.items_table.item(row, 0)
            count_item = self.items_table.item(row, 1)

            if product_item is None or count_item is None:
                return False

            if product_item.data(Qt.UserRole + 1) is not None:
                continue

            if (
                product_item.data(1002) is None
                or count_item.text() != "1"
            ):
                return False

        return True

    def update_distribution_buttons(self):

        if self.read_only:

            self.save_button.setEnabled(False)
            self.save_close_button.setEnabled(False)

            return

        save_text = (
            "Сохранить закупку"
            if self.purchase_id is None
            else "Сохранить изменения"
        )

        self.save_button.setToolTip("")
        self.save_close_button.setToolTip("")

        if (
            self.is_manual_distribution()
            and not self.is_manual_distribution_prepared()
        ):

            self.save_button.setText(
                "Подготовить распределение"
            )

            self.save_button.setEnabled(
                self.items_table.rowCount() > 0
            )

            self.save_close_button.setEnabled(False)

            self.save_close_button.setToolTip(
                "Сначала подготовьте распределение стоимости."
            )

            return

        self.save_button.setText(save_text)

        valid = self._distribution_valid

        self.save_button.setEnabled(valid)
        self.save_close_button.setEnabled(valid)

        if not valid:

            hint = (
                "Для сохранения закупки необходимо "
                "распределить всю закупочную стоимость "
                "и доставку между экземплярами. "
                "Распределённые суммы должны совпадать "
                "с общими суммами закупки."
            )

            self.save_button.setToolTip(hint)
            self.save_close_button.setToolTip(hint)

    def prepare_manual_distribution(self):

        previous_state = self.items_table.blockSignals(True)

        try:
            for row in reversed(
                range(self.items_table.rowCount())
            ):
                product_item = self.items_table.item(row, 0)
                count_item = self.items_table.item(row, 1)

                if product_item is None or count_item is None:
                    continue

                # Существующие экземпляры не разделяем.
                if product_item.data(Qt.UserRole + 1) is not None:
                    continue

                # Уже подготовленные строки не изменяем.
                if product_item.data(1002) is not None:
                    continue

                count = int(count_item.text())

                product_name = product_item.text()

                product_item.setData(
                    1002,
                    product_name
                )

                # Удаляем прежние групповые суммы.
                for column in range(2, 6):
                    self.items_table.takeItem(
                        row,
                        column
                    )

                for index in range(count):

                    target_row = row + index

                    if index > 0:
                        self.items_table.insertRow(
                            target_row
                        )

                        self.items_table.setItem(
                            target_row,
                            0,
                            product_item.clone()
                        )

                    new_count_item = QTableWidgetItem("1")

                    new_count_item.setTextAlignment(
                        Qt.AlignmentFlag.AlignRight
                        | Qt.AlignmentFlag.AlignVCenter
                    )

                    self.items_table.setItem(
                        target_row,
                        1,
                        new_count_item
                    )

            self._manual_prepared = True

        finally:
            self.items_table.blockSignals(previous_state)

        self.refresh_distribution_preview()

    def update_temporary_instance_numbers(self):

        for row in range(self.items_table.rowCount()):

            product_item = self.items_table.item(row, 0)

            if product_item is None:
                continue

            product_name = product_item.data(1002)

            if product_name is None:
                continue

            product_item.setText(
                f"Врем. № {row + 1} — {product_name}"
            )

    def update_manual_edit_flags(self):

        prepared = (
            not self.read_only
            and self.is_manual_distribution()
            and self.is_manual_distribution_prepared()
        )

        self.items_table.setEditTriggers(
            (
                QTableWidget.EditTrigger.DoubleClicked
                | QTableWidget.EditTrigger.EditKeyPressed
            )
            if prepared
            else QTableWidget.EditTrigger.NoEditTriggers
        )

        manual_columns = set()

        if prepared:

            if self.price_distribution_combo.currentData() == MANUAL:
                manual_columns.add(2)

            if self.shipping_distribution_combo.currentData() == MANUAL:
                manual_columns.add(3)

        for row in range(self.items_table.rowCount()):

            for column in range(
                self.items_table.columnCount()
            ):

                cell = self.items_table.item(row, column)

                if cell is None:
                    continue

                flags = cell.flags()

                if column in manual_columns:

                    flags |= Qt.ItemFlag.ItemIsEditable

                else:

                    flags &= ~Qt.ItemFlag.ItemIsEditable

                cell.setFlags(flags)

    def on_manual_amount_changed(self, item):

        if (
            self.read_only
            or getattr(self, "_loading_purchase", False)
            or not self.is_manual_distribution_prepared()
        ):
            return

        column = item.column()

        if column == 2:

            if self.price_distribution_combo.currentData() != MANUAL:
                return

        elif column == 3:

            if self.shipping_distribution_combo.currentData() != MANUAL:
                return

        else:
            return

        text = item.text().replace(",", "").strip()

        if text:

            if (
                not text.isdecimal()
                or int(text) > 100_000_000
            ):

                self.refresh_distribution_preview()

                QMessageBox.warning(
                    self,
                    "Некорректная сумма",
                    "Введите целое неотрицательное число "
                    "не более 100 000 000."
                )

                return

        previous_state = self.items_table.blockSignals(True)

        try:
            item.setData(1003, text)

        finally:
            self.items_table.blockSignals(previous_state)

        self.refresh_distribution_preview()

    def get_manual_distribution_values(self):

        manual_prices = {}
        manual_shipping = {}

        offset = 0

        for row in range(self.items_table.rowCount()):

            product_item = self.items_table.item(row, 0)
            count_item = self.items_table.item(row, 1)

            if product_item is None or count_item is None:
                continue

            instance_id = product_item.data(
                Qt.UserRole + 1
            )

            count = (
                1 if instance_id is not None
                else int(count_item.text())
            )

            if count == 1:

                for column, amounts in (
                    (2, manual_prices),
                    (3, manual_shipping),
                ):

                    cell = self.items_table.item(
                        row,
                        column
                    )

                    if cell is None:
                        continue

                    value = cell.data(1003)

                    if value is not None:
                        amounts[offset] = (
                            None if value == ""
                            else int(value)
                        )

            offset += count

        return {
            "manual_prices": manual_prices,
            "manual_shipping": manual_shipping,
        }

    def get_distribution_row_order(self):

        row_order = []

        for row in range(
            self.items_table.rowCount()
        ):
            product_item = self.items_table.item(row, 0)
            count_item = self.items_table.item(row, 1)

            if product_item is None or count_item is None:
                continue

            instance_id = product_item.data(
                Qt.UserRole + 1
            )

            if instance_id is not None:
                row_order.append(
                    (None, instance_id)
                )
                continue

            product_id = product_item.data(1000)

            count = int(count_item.text())

            for _ in range(count):
                row_order.append(
                    (product_id, None)
                )

        return row_order

    def save_purchase(self):
        self._purchase_save_success = False

        if self.read_only:
            return

        if (
            self.is_manual_distribution()
            and not self.is_manual_distribution_prepared()
        ):

            if self.items_table.rowCount() > 0:
                self.prepare_manual_distribution()

            return

        self.refresh_distribution_preview()

        if not self._distribution_valid:
            return

        if self.purchase_id is not None:
            self.update_existing_purchase()
            return
        items = []
        existing_instance_ids = []

        for row in range(self.items_table.rowCount()):
            product_item = self.items_table.item(row, 0)
            count_item = self.items_table.item(row, 1)

            if product_item is None or count_item is None:
                continue

            existing_instance_id = product_item.data(
                Qt.UserRole + 1
            )

            if existing_instance_id is not None:
                existing_instance_ids.append(
                    existing_instance_id
                )
                continue

            product_id = product_item.data(1000)

            if product_id is None:
                QMessageBox.warning(
                    self,
                    "Ошибка",
                    f"Не удалось определить товар в строке {row + 1}."
                )
                return

            try:
                count = int(count_item.text())
            except ValueError:
                QMessageBox.warning(
                    self,
                    "Ошибка",
                    f"Некорректное количество в строке {row + 1}."
                )
                return

            if count <= 0:
                QMessageBox.warning(
                    self,
                    "Ошибка",
                    "Количество должно быть больше нуля."
                )
                return

            items.append({
                "product_id": product_id,
                "count": count
            })

        if not items and not existing_instance_ids:
            QMessageBox.warning(
                self,
                "Ошибка",
                "Добавьте хотя бы один товар или экземпляр."
            )
            return

        total_purchase_price = self.total_purchase_price.value()
        total_shipping = self.total_shipping.value()

        purchase_date = (
            self.purchase_date.date()
            .toString("yyyy-MM-dd")
        )

        try:
            purchase_id, purchase_number = create_purchase_multi(
                items=items,
                total_purchase_price=total_purchase_price,
                total_shipping=total_shipping,
                purchase_date=purchase_date,
                existing_instance_ids=existing_instance_ids,
                price_method=self.price_distribution_combo.currentData(),
                shipping_method=self.shipping_distribution_combo.currentData(),
                row_order=self.get_distribution_row_order(),
                **self.get_manual_distribution_values()
            )

        except Exception as error:
            QMessageBox.critical(
                self,
                "Ошибка",
                str(error)
            )
            return

        QMessageBox.information(
            self,
            "Готово",
            f"Закупка №{purchase_number:05d} сохранена."
        )

        self.purchase_saved = True
        self.purchase_id = purchase_id

        self.load_purchase(purchase_id)
        self.read_only = True
        self.set_read_only_mode()
        window = self.window()

        if hasattr(window, "tabs"):
            index = window.tabs.indexOf(self)

            if index >= 0:
                window.tabs.setTabText(
                    index,
                    f"Закупка №{purchase_number}"
                )
        self._purchase_save_success = True
        return
        self.product_list.clear()

        self.product_image_pixmap = QPixmap()
        self.product_image.clear()
        self.product_image.setText("Фото товара")

        self.product_search.setEnabled(False)
        self.product_list.setEnabled(False)
        self.count.setEnabled(False)
        self.add_button.setEnabled(False)
        self.add_existing_instance_button.setEnabled(False)
        self.save_button.setEnabled(False)
        self.purchase_date.setEnabled(False)
        self.total_purchase_price.setEnabled(False)
        self.total_shipping.setEnabled(False)

    def update_existing_purchase(self):
        items = []
        existing_instance_ids = []

        for row in range(self.items_table.rowCount()):
            product_item = self.items_table.item(row, 0)
            count_item = self.items_table.item(row, 1)

            if product_item is None or count_item is None:
                continue

            instance_id = product_item.data(Qt.UserRole + 1)

            if instance_id is not None:
                existing_instance_ids.append(instance_id)
                continue

            product_id = product_item.data(1000)

            if product_id is None:
                QMessageBox.warning(
                    self,
                    "Ошибка",
                    f"Не удалось определить товар в строке {row + 1}."
                )
                return

            try:
                count = int(count_item.text())
            except ValueError:
                QMessageBox.warning(
                    self,
                    "Ошибка",
                    f"Некорректное количество в строке {row + 1}."
                )
                return

            if count <= 0:
                QMessageBox.warning(
                    self,
                    "Ошибка",
                    "Количество должно быть больше нуля."
                )
                return

            items.append({
                "product_id": product_id,
                "count": count,
            })

        if not items and not existing_instance_ids:
            QMessageBox.warning(
                self,
                "Ошибка",
                "В закупке должен остаться хотя бы один экземпляр."
            )
            return

        try:
            update_purchase(
                purchase_id=self.purchase_id,
                total_purchase_price=self.total_purchase_price.value(),
                total_shipping=self.total_shipping.value(),
                purchase_date=self.purchase_date.date().toString("yyyy-MM-dd"),
                items=items,
                existing_instance_ids=existing_instance_ids,
                price_method=self.price_distribution_combo.currentData(),
                shipping_method=self.shipping_distribution_combo.currentData(),
                row_order=self.get_distribution_row_order(),
                **self.get_manual_distribution_values()
            )
        except Exception as error:
            QMessageBox.critical(
                self,
                "Ошибка",
                str(error)
            )
            return

        if (
            self.price_distribution_combo.currentData() == KEEP
            and
            self.shipping_distribution_combo.currentData() == KEEP
        ):
            message = "Изменения закупки сохранены."
        else:
            message = (
                "Закупка обновлена. "
                "Себестоимость и прибыль пересчитаны."
            )

        QMessageBox.information(
            self,
            "Готово",
            message
        )

        self.load_purchase(self.purchase_id)
        self.read_only = True
        self.set_read_only_mode()
        self._purchase_save_success = True

    def save_purchase_and_close(self):
        self.save_purchase()

        if not getattr(
            self,
            "_purchase_save_success",
            False
        ):
            return

        tab_widget = self.parentWidget()

        while tab_widget is not None:
            if hasattr(tab_widget, "indexOf") and hasattr(
                tab_widget,
                "removeTab"
            ):
                tab_index = tab_widget.indexOf(self)

                if tab_index != -1:
                    tab_widget.removeTab(tab_index)
                    self.deleteLater()
                    return

            tab_widget = tab_widget.parentWidget()

        QMessageBox.warning(
            self,
            "Закрытие закупки",
            "Не удалось найти вкладку закупки для закрытия."
        )

    def show_product_list_context_menu(self, position):
        item = self.product_list.itemAt(position)

        if item is None:
            return

        product_id = item.data(1000)

        if not product_id:
            return

        menu = QMenu(self)

        add_open_product_action(
            menu,
            self.main_window,
            product_id
        )

        menu.exec(
            self.product_list.mapToGlobal(position)
        )