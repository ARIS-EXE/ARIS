from PySide6.QtCore import QDate, Qt
from PySide6.QtGui import QPixmap
from app_paths import IMAGE_DIR
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QGridLayout,
    QHeaderView,
    QSizePolicy,
    QListWidget,
    QListWidgetItem,
    QLabel,
    QLineEdit,
    QDateEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QMessageBox,
    QApplication,
    QMenu
)
from database.database import get_connection
from models.calculations import calculate_profit
from models.commission_formula import evaluate_formula, FormulaError
from licensing.access_manager import (
    DELIVERY_OPTIONS,
    COMMISSION_FORMULA,
    check_feature_access,
)
from ui.context_menus import (
    add_open_product_action,
    add_open_instance_action,
    add_open_purchase_action,
    add_returned_instance_sell_action,
    add_write_off_action,
    return_instance_with_dialog,
)

class AmountSpinBox(QSpinBox):

    def keyPressEvent(self, event):
        if (
            event.text().isdecimal()
            and self.value() == 0
            and self.lineEdit().text().strip() == "0"
        ):
            self.selectAll()

        super().keyPressEvent(event)

class SaleCard(QWidget):

    def __init__(self, sale_id=None, edit_mode=False, main_window=None):
        super().__init__()

        self.main_window = main_window
        self.sale_id = sale_id
        self.edit_mode = edit_mode
        self.sale_completed = sale_id is not None
        self.selected_instance_ids = set()
        self.existing_item_values = {}
        self.pending_deleted_sale_item_ids = set()
        layout = QVBoxLayout()

        # Таблица экземпляров
        self.items_table = QTableWidget()
        self.items_table.installEventFilter(self)
        self.items_table.setEditTriggers(
            QTableWidget.NoEditTriggers
        )

        self.items_table.setSelectionBehavior(
            QTableWidget.SelectRows
        )
        self.items_table.setContextMenuPolicy(
            Qt.CustomContextMenu
        )

        self.items_table.customContextMenuRequested.connect(
            self.show_item_context_menu
        )
        self.items_table.setColumnCount(
            12
        )

        self.items_table.setHorizontalHeaderLabels([
            "№",
            "Производитель",
            "Артикул",
            "Название",
            "Штрихкод",
            "Закупка",
            "Закуп. доставка",
            "Цена продажи",
            "Доставка",
            "Упаковка",
            "Комиссия",
            "Прибыль"
        ])

        header = self.items_table.horizontalHeader()
        for column in range(self.items_table.columnCount()):
            header.setSectionResizeMode(
                column, QHeaderView.ResizeMode.ResizeToContents
            )
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.items_table.setHorizontalScrollMode(
            QTableWidget.ScrollMode.ScrollPerPixel
        )
        layout.addWidget(self.items_table, 1)

        # Итоги под соответствующими столбцами, как в закупке.
        self.totals_widget = QWidget()
        self.totals_widget.setFixedHeight(self.fontMetrics().height() + 14)
        self.totals_viewport = QWidget(self.totals_widget)
        self.total_labels = []
        for column in range(self.items_table.columnCount()):
            label = QLabel("", self.totals_viewport)
            label.setStyleSheet("font-weight: bold;")
            label.setContentsMargins(4, 0, 4, 0)
            label.setAlignment(
                (Qt.AlignmentFlag.AlignLeft if column < 5
                 else Qt.AlignmentFlag.AlignRight)
                | Qt.AlignmentFlag.AlignVCenter
            )
            self.total_labels.append(label)
        layout.addWidget(self.totals_widget)
        self.premium_expenses_hint = QLabel(
            "При заполнении некоторых позиций "
            "платные настройки были недоступны. "
            "Проверьте стоимость доставки, упаковки и комиссии."
        )

        self.premium_expenses_hint.setWordWrap(True)

        self.premium_expenses_hint.setStyleSheet(
            "color: #b8860b;"
        )

        self.premium_expenses_hint.hide()

        layout.addWidget(self.premium_expenses_hint)
        header.sectionResized.connect(self.sync_totals_columns)
        header.geometriesChanged.connect(self.sync_totals_columns)
        self.items_table.horizontalScrollBar().valueChanged.connect(
            self.sync_totals_columns
        )
        self.items_table.viewport().installEventFilter(self)

        # Нижняя рабочая область: поиск, управление, фото (4:3:2).
        main_area = QHBoxLayout()
        main_area.setSpacing(12)
        left_area = QVBoxLayout()
        self.instance_search = QLineEdit()
        self.instance_search.setPlaceholderText(
            "Штрихкод, артикул, название, № экземпляра..."
        )
        self.instance_list = QListWidget()
        self.instance_list.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored
        )
        left_area.addWidget(self.instance_search)
        left_area.addWidget(self.instance_list, 1)
        main_area.addLayout(left_area, 4)

        controls_layout = QGridLayout()
        controls_layout.setHorizontalSpacing(8)
        controls_layout.setVerticalSpacing(5)
        controls_layout.setColumnStretch(0, 1)
        controls_layout.setColumnStretch(1, 1)
        self.number = QLabel("Новая")
        controls_layout.addWidget(QLabel("Номер продажи:"), 0, 0)
        controls_layout.addWidget(self.number, 0, 1)
        self.sale_date = QDateEdit()
        self.sale_date.setDate(QDate.currentDate())
        self.sale_date.setCalendarPopup(True)
        controls_layout.addWidget(QLabel("Дата продажи:"), 1, 0)
        controls_layout.addWidget(self.sale_date, 1, 1)
        controls_layout.addWidget(QLabel("Комментарий:"), 2, 0, 1, 2)
        self.comment = QLineEdit()
        controls_layout.addWidget(self.comment, 3, 0, 1, 2)
        self.add_item_button = QPushButton("Добавить экземпляр")
        controls_layout.setRowStretch(4, 1)

        controls_layout.addWidget(
            self.add_item_button, 5, 0, 1, 2
        )
        self.complete_button = QPushButton(
            "Сохранить изменения" if self.edit_mode else "Завершить продажу"
        )
        self.complete_close_button = QPushButton(
            "Сохранить и закрыть" if self.edit_mode else "Завершить и закрыть"
        )
        controls_layout.addWidget(self.complete_button, 6, 0)
        controls_layout.addWidget(self.complete_close_button, 6, 1)
        main_area.addLayout(controls_layout, 3)

        self.product_image = QLabel("Фото товара")
        self.product_image_pixmap = QPixmap()
        self.product_image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.product_image.setMinimumWidth(200)
        self.product_image.setMinimumHeight(255)
        self.product_image.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored
        )
        main_area.addWidget(self.product_image, 2)
        layout.addLayout(main_area, 0)

        self.complete_button.clicked.connect(self.on_complete_button_clicked)
        self.complete_close_button.clicked.connect(self.on_complete_and_close)
        self.add_item_button.clicked.connect(self.add_item)
        self.instance_search.textChanged.connect(self.refresh_available_instances)
        self.instance_list.itemDoubleClicked.connect(self.add_item)
        self.instance_list.currentItemChanged.connect(self.update_search_image)
        self.instance_list.itemClicked.connect(self.update_search_image)
        self.instance_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.instance_list.customContextMenuRequested.connect(
            self.show_search_context_menu
        )
        self.items_table.currentCellChanged.connect(self.update_table_product_image)
        self.items_table.cellClicked.connect(self.update_table_product_image)
        self.setLayout(layout)

        if self.sale_id is not None:
            self.load_sale()
        else:
            self.update_totals()
            self.refresh_available_instances()
        self.sync_totals_columns()

    def sync_totals_columns(self, *_):
        viewport = self.items_table.viewport().geometry()
        height = self.totals_widget.height()
        self.totals_viewport.setGeometry(
            viewport.x(), 0, viewport.width(), height
        )
        header = self.items_table.horizontalHeader()
        for column, label in enumerate(self.total_labels):
            label.setGeometry(
                header.sectionViewportPosition(column), 0,
                header.sectionSize(column), height
            )

    def can_add_instances(self):
        return self.edit_mode or not self.sale_completed

    def refresh_available_instances(self, *_):
        from models.instance import search_instances

        current = self.instance_list.currentItem()
        selected_id = current.data(Qt.UserRole) if current else None
        self.instance_list.clear()
        if not self.can_add_instances():
            return

        # Пока поисковый запрос пустой — ничего не загружаем.
        words = self.instance_search.text().casefold().split()

        if not words:
            return
        for result in search_instances(""):
            instance_id, product_id, number, maker, article, name, barcode = result[:7]
            if instance_id in self.selected_instance_ids:
                continue
            fields = [str(v or "").casefold() for v in
                      (number, maker, article, name, barcode)]
            # Номер можно вводить и с символом №.
            fields.append(f"№{number}".casefold())
            if not all(any(word in field for field in fields) for word in words):
                continue
            text = " | ".join(str(v) for v in
                              (f"№{number}", maker, article, name) if v)
            if barcode:
                text += f" | ШК: {barcode}"
            item = QListWidgetItem(text)
            item.setData(Qt.UserRole, instance_id)
            item.setData(Qt.UserRole + 1, product_id)
            self.instance_list.addItem(item)
            if instance_id == selected_id:
                self.instance_list.setCurrentItem(item)

        if selected_id is not None and self.instance_list.currentItem() is None:
            row = self.items_table.currentRow()
            if row >= 0:
                self.update_table_product_image(row, 0)
            else:
                self.product_image_pixmap = QPixmap()
                self.product_image.clear()
                self.product_image.setText("Фото товара")

    def add_item(self, *_):
        if not self.can_add_instances():
            return
        item = self.instance_list.currentItem()
        if item is None:
            QMessageBox.warning(self, "Продажа", "Выберите экземпляр.")
            return
        self.add_instance_by_id(item.data(Qt.UserRole))

    def update_search_image(self, current, previous=None):
        if current is not None:
            self.show_instance_image(current.data(Qt.UserRole))

    def update_table_product_image(self, row, column, *args):
        if row < 0:
            return
        item = self.items_table.item(row, 0)
        if item is not None:
            self.show_instance_image(item.data(Qt.UserRole))

    def show_instance_image(self, instance_id):
        connection = get_connection()
        try:
            result = connection.execute(
                """
                SELECT p.image_path
                FROM instances i
                JOIN products p ON p.id = i.product_id
                WHERE i.id = ?
                """,
                (instance_id,)
            ).fetchone()
        finally:
            connection.close()
        self.show_product_image(result[0] if result else None)

    def show_product_image(self, image_filename):
        self.product_image_pixmap = (
            QPixmap(str(IMAGE_DIR / image_filename))
            if image_filename else QPixmap()
        )
        if self.product_image_pixmap.isNull():
            self.product_image.clear()
            self.product_image.setText("Фото отсутствует")
        else:
            self.update_product_image_size()

    def update_product_image_size(self):
        if not self.product_image_pixmap.isNull():
            self.product_image.setPixmap(self.product_image_pixmap.scaled(
                self.product_image.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation
            ))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "product_image_pixmap"):
            self.update_product_image_size()

    def refresh_after_write_off(self):
        self.refresh_available_instances()
        if self.main_window is not None:
            self.main_window.refresh_inventory()
            self.main_window.dashboard.refresh()

    def add_available_write_off_action(self, menu, instance_id):
        from models.instance import get_instance_for_sale
        if get_instance_for_sale(instance_id) is None:
            return
        add_write_off_action(
            menu=menu,
            parent=self,
            instance_id=instance_id,
            status="in_stock",
            on_success=self.refresh_after_write_off
        )

    def show_search_context_menu(self, position):
        item = self.instance_list.itemAt(position)
        if item is None or self.main_window is None:
            return
        instance_id = item.data(Qt.UserRole)
        menu = QMenu(self)
        add_open_product_action(menu, self.main_window, item.data(Qt.UserRole + 1))
        add_open_instance_action(menu, self.main_window, instance_id)
        add_open_purchase_action(menu, self.main_window, instance_id)
        self.add_available_write_off_action(menu, instance_id)
        menu.exec(self.instance_list.viewport().mapToGlobal(position))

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
                widget = self.items_table.cellWidget(row, column)

                if widget is not None and hasattr(widget, "value"):
                    values.append(str(widget.value()))
                else:
                    item = self.items_table.item(row, column)
                    values.append(item.text() if item else "")

            QApplication.clipboard().setText(
                "\t".join(values)
            )

            return True

        return super().eventFilter(obj, event)

    def load_sale(self):
        self.premium_expenses_hint.hide()
        from models.sale import (
            get_sale,
            get_sale_items
        )

        sale = get_sale(
            self.sale_id
        )

        if sale is None:
            QMessageBox.warning(
                self,
                "Продажа",
                "Продажа не найдена."
            )
            return

        # Номер
        self.number.setText(
            f"№{sale[1]:05d}"
        )

        # Дата
        sale_date = QDate.fromString(
            sale[2],
            "yyyy-MM-dd"
        )

        if sale_date.isValid():
            self.sale_date.setDate(
                sale_date
            )

        # Комментарий
        self.comment.setText(
            sale[4] or ""
        )

        # Очищаем ранее загруженные позиции.
        self.items_table.setRowCount(0)
        self.existing_item_values.clear()
        self.selected_instance_ids.clear()
        self.pending_deleted_sale_item_ids.clear()
        self.product_image_pixmap = QPixmap()
        self.product_image.clear()
        self.product_image.setText("Фото товара")

        # Загружаем позиции
        items = get_sale_items(
            self.sale_id
        )

        for sale_item in items:
            self.add_existing_item(
                sale_item
            )

        if not self.edit_mode:
            # Режим просмотра
            self.sale_date.setEnabled(
                False
            )

            self.comment.setReadOnly(
                True
            )

            self.add_item_button.setEnabled(
                False
            )

            self.complete_button.setEnabled(
                False
            )
            self.complete_close_button.setEnabled(
                False
            )
        else:
            # Режим редактирования
            self.sale_date.setEnabled(
                True
            )

            self.comment.setReadOnly(
                False
            )

            self.add_item_button.setEnabled(
                True
            )

            self.complete_button.setEnabled(
                True
            )
            self.complete_close_button.setEnabled(
                True
            )

        self.instance_search.setEnabled(self.can_add_instances())
        self.instance_list.setEnabled(self.can_add_instances())
        self.refresh_available_instances()
        self.update_totals()

    def add_existing_item(
        self,
        sale_item
    ):
        (
            sale_item_id,
            instance_id,
            product_id,
            internal_number,
            manufacturer,
            part_number,
            product_name,
            barcode,
            purchase_price,
            purchase_shipping,
            sale_price,
            buyer_shipping,
            packaging,
            commission,
            profit,
            active
        ) = sale_item

        row = self.items_table.rowCount()

        self.items_table.insertRow(
            row
        )

        self.items_table.setRowHeight(
            row,
            30
        )

        # Сохраняем исходные значения позиции.
        self.existing_item_values[row] = {
            "sale_item_id": sale_item_id,
            "product_id": product_id,
            "sale_price": sale_price or 0,
            "buyer_shipping": buyer_shipping or 0,
            "packaging": packaging or 0,
            "commission": commission or 0,
            "profit": profit or 0,
            "active": bool(active)
        }

        self.selected_instance_ids.add(instance_id)

        # № экземпляра
        number_item = QTableWidgetItem(
            str(internal_number)
        )

        number_item.setData(
            Qt.UserRole,
            instance_id
        )

        self.items_table.setItem(
            row,
            0,
            number_item
        )

        # Производитель
        self.items_table.setItem(
            row,
            1,
            QTableWidgetItem(
                manufacturer or ""
            )
        )

        self.items_table.setItem(
            row,
            2,
            QTableWidgetItem(
                part_number or ""
            )
        )

        self.items_table.setItem(
            row,
            3,
            QTableWidgetItem(
                product_name or ""
            )
        )

        self.items_table.setItem(
            row,
            4,
            QTableWidgetItem(
                barcode or ""
            )
        )

        self.items_table.setItem(
            row,
            5,
            QTableWidgetItem(
                str(purchase_price or 0)
            )
        )

        self.items_table.setItem(
            row,
            6,
            QTableWidgetItem(
                str(purchase_shipping or 0)
            )
        )

        # Цена продажи
        sale_price_widget = AmountSpinBox()

        sale_price_widget.setRange(
            0,
            999999999
        )
        sale_price_widget.setAlignment(Qt.AlignmentFlag.AlignRight)
        sale_price_widget.setValue(
            sale_price or 0
        )

        # В режиме просмотра поле заблокировано.
        sale_price_widget.setEnabled(
            self.edit_mode
        )

        self.items_table.setCellWidget(
            row,
            7,
            sale_price_widget
        )

        # Доставка покупателя
        buyer_shipping_widget = AmountSpinBox()

        buyer_shipping_widget.setRange(
            0,
            999999999
        )
        buyer_shipping_widget.setAlignment(Qt.AlignmentFlag.AlignRight)
        buyer_shipping_widget.setValue(
            buyer_shipping or 0
        )

        buyer_shipping_widget.setEnabled(
            self.edit_mode
        )

        self.items_table.setCellWidget(
            row,
            8,
            buyer_shipping_widget
        )

        # Упаковка
        packaging_widget = AmountSpinBox()

        packaging_widget.setRange(
            0,
            999999999
        )
        packaging_widget.setAlignment(Qt.AlignmentFlag.AlignRight)
        packaging_widget.setValue(
            packaging or 0
        )

        packaging_widget.setEnabled(
            self.edit_mode
        )

        self.items_table.setCellWidget(
            row,
            9,
            packaging_widget
        )

        # Комиссия
        commission_widget = AmountSpinBox()

        commission_widget.setRange(
            0,
            999999999
        )
        commission_widget.setAlignment(Qt.AlignmentFlag.AlignRight)
        commission_widget.setValue(
            commission or 0
        )

        commission_widget.setEnabled(
            self.edit_mode
        )

        self.items_table.setCellWidget(
            row,
            10,
            commission_widget
        )

        # Обновление прибыли
        sale_price_widget.valueChanged.connect(
            lambda value,
            current_item=number_item:
            self.update_existing_item_profit(
                self.items_table.row(current_item)
            )
        )

        buyer_shipping_widget.valueChanged.connect(
            lambda value,
            current_item=number_item:
            self.update_existing_item_profit(
                self.items_table.row(current_item)
            )
        )

        packaging_widget.valueChanged.connect(
            lambda value,
            current_item=number_item:
            self.update_existing_item_profit(
                self.items_table.row(current_item)
            )
        )

        commission_widget.valueChanged.connect(
            lambda value,
            current_item=number_item:
            self.update_existing_item_profit(
                self.items_table.row(current_item)
            )
        )

        # Прибыль
        if self.edit_mode and active:
            self.update_profit(
                row,
                sale_price_widget,
                buyer_shipping_widget,
                packaging_widget,
                commission_widget,
                purchase_price or 0,
                purchase_shipping or 0
            )
        else:
            self.items_table.setItem(
                row,
                11,
                QTableWidgetItem(
                    str(profit or 0)
                )
            )

        if not active:
            for column in range(
                self.items_table.columnCount()
            ):
                item = self.items_table.item(
                    row,
                    column
                )

                if item is not None:
                    item.setForeground(
                        Qt.gray
                    )

            sale_price_widget.setEnabled(False)
            buyer_shipping_widget.setEnabled(False)
            packaging_widget.setEnabled(False)
            commission_widget.setEnabled(False)

    def create_sale(self):
        self.sale_started = True

        self.create_button.setEnabled(
            False
        )

        self.create_button.setText(
            "Продажа начата"
        )

        self.add_item_button.setEnabled(
            True
        )

    def add_instance_by_id(self, instance_id):
        from models.instance import get_instance_for_sale

        if not self.can_add_instances() or instance_id in self.selected_instance_ids:
            return False

        result = get_instance_for_sale(instance_id)

        if result is None:
            QMessageBox.warning(
                self,
                "Экземпляр недоступен",
                "Экземпляр не найден или уже выбыл со склада."
            )
            self.refresh_available_instances()
            return False

        self.select_instance(
            result[0],
            result[1],
            result[2],
            result[3],
            result[4],
            result[5],
            result[6],
            result[8],
            result[9],
            result[10],
            result[11],
            result[12],
            result[13],
            result[14]
        )

        self.refresh_available_instances()
        self.items_table.selectRow(self.items_table.rowCount() - 1)
        self.show_instance_image(instance_id)
        return True

    def show_item_context_menu(self, position):
        row = self.items_table.rowAt(position.y())

        if row < 0:
            return

        table_item = self.items_table.item(row, 0)

        instance_id = None
        product_id = None

        if table_item is not None:
            instance_id = table_item.data(Qt.UserRole)

        values = self.existing_item_values.get(row)

        if values is not None:
            product_id = values.get("product_id")

        if product_id is None and table_item is not None:
            product_id = table_item.data(Qt.UserRole + 1)

        menu = QMenu(self)

        if self.main_window is not None:
            if product_id is not None:
                add_open_product_action(
                    menu,
                    self.main_window,
                    product_id
                )

            if instance_id is not None:
                add_open_instance_action(
                    menu,
                    self.main_window,
                    instance_id
                )
            if instance_id is not None:
                add_open_purchase_action(
                    menu,
                    self.main_window,
                    instance_id
                )
        delete_action = None
        return_action = None

        is_returned = (
            values is not None
            and not values["active"]
        )

        if (
            self.sale_id is not None
            and values is not None
            and instance_id is not None
            and self.main_window is not None
        ):
            menu.addSeparator()

            if is_returned:
                add_returned_instance_sell_action(
                    menu,
                    self.main_window,
                    instance_id
                )
                self.add_available_write_off_action(menu, instance_id)

            elif not self.edit_mode:
                return_action = menu.addAction(
                    "Сделать возврат"
                )

        if (
            not is_returned
            and (
                self.edit_mode
                or (
                    self.sale_id is None
                    and not self.sale_completed
                )
            )
        ):
            if not menu.isEmpty():
                menu.addSeparator()

            delete_action = menu.addAction(
                "Удалить из продажи"
            )

        if menu.isEmpty():
            return

        action = menu.exec(
            self.items_table.viewport().mapToGlobal(
                position
            )
        )
        if (
            return_action is not None
            and action == return_action
        ):
            return_instance_with_dialog(
                self,
                self.sale_id,
                instance_id
            )
            return
        if delete_action is not None and action == delete_action:
            self.items_table.selectRow(row)

            if values is not None:
                self.remove_existing_item()
            else:
                self.remove_selected_item()

    def confirm_remove_item(self):
        message = QMessageBox(self)

        message.setIcon(QMessageBox.Icon.Question)
        message.setWindowTitle("Удаление")
        message.setText("Удалить экземпляр из продажи?")

        message.setStandardButtons(
            QMessageBox.StandardButton.Yes
            | QMessageBox.StandardButton.No
        )

        message.button(
            QMessageBox.StandardButton.Yes
        ).setText("Да")

        message.button(
            QMessageBox.StandardButton.No
        ).setText("Нет")

        message.setDefaultButton(
            QMessageBox.StandardButton.No
        )

        return (
            message.exec()
            == QMessageBox.StandardButton.Yes
        )

    def remove_selected_item(self):
        row = self.items_table.currentRow()

        if row < 0:
            return

        if not self.confirm_remove_item():
            return

        self.remove_table_row(row)

    def remove_existing_item(self):
        row = self.items_table.currentRow()

        if row < 0:
            return

        values = self.existing_item_values.get(
            row
        )

        if values is None or not values["active"]:
            return

        if not self.confirm_remove_item():
            return

        sale_item_id = values["sale_item_id"]

        self.pending_deleted_sale_item_ids.add(
            sale_item_id
        )

        self.remove_table_row(row)

    def refresh_premium_expenses_hint(self):
        if self.items_table.rowCount() == 0:
            self.premium_expenses_hint.hide()
            return

        warning_required = False

        for row in range(self.items_table.rowCount()):
            shipping = self.items_table.cellWidget(row, 8)
            commission = self.items_table.cellWidget(row, 10)

            if (
                shipping is not None
                and shipping.property("premium_delivery_blocked")
            ):
                warning_required = True
                break

            if (
                commission is not None
                and commission.property("premium_formula_blocked")
            ):
                warning_required = True
                break

        self.premium_expenses_hint.setVisible(
            warning_required
        )

    def remove_table_row(self, row):
        instance_id = self.items_table.item(
            row, 0
        ).data(Qt.UserRole)

        self.items_table.removeRow(row)
        self.selected_instance_ids.discard(instance_id)

        self.existing_item_values = {
            old_row - (old_row > row): values
            for old_row, values in self.existing_item_values.items()
            if old_row != row
        }

        self.update_totals()
        self.refresh_available_instances()
        self.refresh_premium_expenses_hint()

    def select_instance(
        self,
        instance_id,
        product_id,
        internal_number,
        manufacturer,
        part_number,
        product_name,
        barcode,
        purchase_price,
        purchase_shipping,
        default_buyer_shipping,
        default_packaging,
        default_delivery_option_id,
        default_commission_type,
        default_commission_value
    ):
        if hasattr(
            self,
            "selected_instance_ids"
        ):
            if instance_id in self.selected_instance_ids:
                return
        else:
            self.selected_instance_ids = set()

        self.selected_instance_ids.add(
            instance_id
        )

        self.selected_instance_id = instance_id
        from database.database import get_connection

        connection = get_connection()

        try:
            cursor = connection.execute(
                """
                SELECT manufacturer_price
                FROM products
                WHERE id = ?
                """,
                (product_id,)
            )
            product_data = cursor.fetchone()

            cursor = connection.execute(
                """
                SELECT value
                FROM app_settings
                WHERE key = 'commission_formula'
                """
            )
            formula_data = cursor.fetchone()
        finally:
            connection.close()

        manufacturer_price = (
            product_data[0]
            if product_data and product_data[0] not in (None, 0)
            else None
        )
        commission_formula = (
            formula_data[0] if formula_data else ""
        )
        row = self.items_table.rowCount()

        self.items_table.insertRow(
            row
        )

        self.items_table.setRowHeight(
            row,
            30
        )

        self.items_table.setItem(
            row,
            0,
            QTableWidgetItem(
                str(internal_number)
            )
        )

        self.items_table.item(
            row,
            0
        ).setData(
            Qt.UserRole,
            instance_id
        )

        self.items_table.item(
            row,
            0
        ).setData(
            Qt.UserRole + 1,
            product_id
        )

        self.items_table.setItem(
            row,
            1,
            QTableWidgetItem(
                manufacturer or ""
            )
        )

        self.items_table.setItem(
            row,
            2,
            QTableWidgetItem(
                part_number or ""
            )
        )

        self.items_table.setItem(
            row,
            3,
            QTableWidgetItem(
                product_name
            )
        )

        self.items_table.setItem(
            row,
            4,
            QTableWidgetItem(
                barcode or ""
            )
        )

        self.items_table.setItem(
            row,
            5,
            QTableWidgetItem(
                str(purchase_price)
            )
        )

        self.items_table.setItem(
            row,
            6,
            QTableWidgetItem(
                str(purchase_shipping)
            )
        )

        sale_price = AmountSpinBox()

        sale_price.setRange(
            0,
            999999999
        )
        sale_price.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.items_table.setCellWidget(
            row,
            7,
            sale_price
        )
        delivery_shipping = None
        delivery_packaging = None

        delivery_option_blocked = (
            default_delivery_option_id is not None
            and not check_feature_access(
                DELIVERY_OPTIONS
            )["allowed"]
        )

        if (
            default_delivery_option_id is not None
            and not delivery_option_blocked
        ):
            connection = get_connection()

            try:
                cursor = connection.execute(
                    """
                    SELECT shipping_cost, packaging_cost
                    FROM delivery_options
                    WHERE id = ?
                    """,
                    (default_delivery_option_id,)
                )

                delivery_option = cursor.fetchone()

                if delivery_option is not None:
                    delivery_shipping = delivery_option[0]
                    delivery_packaging = delivery_option[1]

            finally:
                connection.close()

        if delivery_shipping is None:
            delivery_shipping = default_buyer_shipping

        if delivery_packaging is None:
            delivery_packaging = default_packaging
        buyer_shipping = AmountSpinBox()

        buyer_shipping.setRange(
            0,
            999999999
        )
        buyer_shipping.setAlignment(Qt.AlignmentFlag.AlignRight)
        buyer_shipping.setValue(
            delivery_shipping or 0
        )

        self.items_table.setCellWidget(
            row,
            8,
            buyer_shipping
        )

        packaging = AmountSpinBox()

        packaging.setRange(
            0,
            999999999
        )
        packaging.setAlignment(Qt.AlignmentFlag.AlignRight)
        packaging.setValue(
            delivery_packaging or 0
        )

        self.items_table.setCellWidget(
            row,
            9,
            packaging
        )
        if delivery_option_blocked:
            hint = (
                "Способ доставки недоступен без подписки ARIS. "
                "Используются ручные значения карточки товара."
            )

            buyer_shipping.setToolTip(hint)
            packaging.setToolTip(hint)

            buyer_shipping.setProperty(
                "premium_delivery_blocked", True
            )

            self.refresh_premium_expenses_hint()
        commission = AmountSpinBox()

        commission.setProperty(
            "manual",
            False
        )

        commission.setRange(
            0,
            999999999
        )
        commission.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.items_table.setCellWidget(
            row,
            10,
            commission
        )
        commission.setProperty("auto_updating", False)

        def mark_manual_commission(*_):
            if not commission.property("auto_updating"):
                commission.setProperty("manual", True)

                if commission.property(
                    "premium_formula_blocked"
                ):
                    commission.setProperty(
                        "premium_formula_blocked", False
                    )

                    commission.setToolTip("")

                    self.refresh_premium_expenses_hint()

        def set_auto_commission(value):
            commission.setProperty("auto_updating", True)

            try:
                commission.setValue(value)
            finally:
                commission.setProperty("auto_updating", False)

        commission.valueChanged.connect(
            mark_manual_commission
        )

        commission.lineEdit().textEdited.connect(
            mark_manual_commission
        )
        commission.setProperty("warning_shown", False)
        if default_commission_type == "formula":
            if not check_feature_access(
                COMMISSION_FORMULA
            )["allowed"]:
                commission.setToolTip(
                    "Расчёт по формуле доступен "
                    "по подписке ARIS. "
                    "Введите комиссию вручную."
                )

                commission.setProperty(
                    "premium_formula_blocked", True
                )

                self.refresh_premium_expenses_hint()

        def update_commission(value):
            if commission.property("manual"):
                return

            if default_commission_type == "formula":
                if not check_feature_access(
                    COMMISSION_FORMULA
                )["allowed"]:
                    set_auto_commission(0)

                    commission.setToolTip(
                        "Расчёт по формуле доступен "
                        "по подписке ARIS. "
                        "Введите комиссию вручную."
                    )

                    commission.setProperty(
                        "premium_formula_blocked", True
                    )

                    self.refresh_premium_expenses_hint()
                    return

                commission.setToolTip("")
                commission.setProperty(
                    "premium_formula_blocked", False
                )

                self.refresh_premium_expenses_hint()
            if value <= 0:
                set_auto_commission(0)
                return

            if default_commission_type == "percent":
                result = (
                    value * (default_commission_value or 0) / 100
                )

            elif default_commission_type == "fixed":
                result = default_commission_value or 0

            elif default_commission_type == "formula":
                if not commission_formula:
                    set_auto_commission(0)

                    if not commission.property("warning_shown"):
                        commission.setProperty(
                            "warning_shown", True
                        )

                        QMessageBox.warning(
                            self,
                            "Комиссия",
                            "Глобальная формула комиссии не задана. "
                            "Введите комиссию вручную."
                        )

                    return

                values = {
                    "sale_price": value,
                    "manufacturer_price": manufacturer_price,
                    "purchase_price": purchase_price,
                    "purchase_shipping": purchase_shipping,
                    "packaging": packaging.value(),
                    "buyer_shipping": buyer_shipping.value(),
                }

                try:
                    result = evaluate_formula(
                        commission_formula,
                        values
                    )

                except FormulaError as error:
                    set_auto_commission(0)

                    if not commission.property("warning_shown"):
                        commission.setProperty(
                            "warning_shown", True
                        )

                        QMessageBox.warning(
                            self,
                            "Ошибка расчёта комиссии",
                            f"Формула: {commission_formula}\n\n"
                            f"Причина: {error}\n\n"
                            "Введите комиссию вручную."
                        )

                    return

            else:
                set_auto_commission(0)
                return

            set_auto_commission(
                max(0, round(result))
            )

        sale_price.valueChanged.connect(update_commission)
        if default_commission_type == "formula":
            buyer_shipping.valueChanged.connect(
                lambda *_: update_commission(
                    sale_price.value()
                )
            )

            packaging.valueChanged.connect(
                lambda *_: update_commission(
                    sale_price.value()
                )
            )
        number_item = self.items_table.item(row, 0)

        sale_price.valueChanged.connect(
            lambda: (
                self.update_profit(
                    self.items_table.row(number_item),
                    sale_price,
                    buyer_shipping,
                    packaging,
                    commission,
                    purchase_price,
                    purchase_shipping
                ),
                self.update_totals()
            )
        )

        buyer_shipping.valueChanged.connect(
            lambda: (
                self.update_profit(
                    self.items_table.row(number_item),
                    sale_price,
                    buyer_shipping,
                    packaging,
                    commission,
                    purchase_price,
                    purchase_shipping
                ),
                self.update_totals()
            )
        )

        packaging.valueChanged.connect(
            lambda: (
                self.update_profit(
                    self.items_table.row(number_item),
                    sale_price,
                    buyer_shipping,
                    packaging,
                    commission,
                    purchase_price,
                    purchase_shipping
                ),
                self.update_totals()
            )
        )

        commission.valueChanged.connect(
            lambda: (
                self.update_profit(
                    self.items_table.row(number_item),
                    sale_price,
                    buyer_shipping,
                    packaging,
                    commission,
                    purchase_price,
                    purchase_shipping
                ),
                self.update_totals()
            )
        )

        self.update_profit(
            row,
            sale_price,
            buyer_shipping,
            packaging,
            commission,
            purchase_price,
            purchase_shipping
        )

        self.update_totals()

    def update_existing_item_profit(self, row):
        values = self.existing_item_values.get(row)

        if values is None or not values["active"]:
            return

        sale_price_widget = self.items_table.cellWidget(row, 7)
        buyer_shipping_widget = self.items_table.cellWidget(row, 8)
        packaging_widget = self.items_table.cellWidget(row, 9)
        commission_widget = self.items_table.cellWidget(row, 10)

        if (
            sale_price_widget is None
            or buyer_shipping_widget is None
            or packaging_widget is None
            or commission_widget is None
        ):
            return

        self.update_profit(
            row,
            sale_price_widget,
            buyer_shipping_widget,
            packaging_widget,
            commission_widget,
            self._item_number(row, 5),
            self._item_number(row, 6)
        )

        self.update_totals()

    def update_profit(
        self,
        row,
        sale_price,
        buyer_shipping,
        packaging,
        commission,
        purchase_price,
        purchase_shipping
    ):
        if row < 0:
            return
        profit = calculate_profit(
            sale_price.value(),
            buyer_shipping.value(),
            packaging.value(),
            commission.value(),
            purchase_price,
            purchase_shipping
        )

        self.items_table.setItem(
            row,
            11,
            QTableWidgetItem(
                str(profit)
            )
        )
    def on_complete_button_clicked(self):
        if self.edit_mode and self.sale_id is not None:
            self.save_sale_changes()
            return

        self.complete_sale()

    def on_complete_and_close(self):
        if self.edit_mode and self.sale_id is not None:
            self._sale_save_success = False
            self.save_sale_changes()

            if not self._sale_save_success:
                return

        else:
            self._sale_save_success = False
            self.complete_sale()

            if not self._sale_save_success:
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
            "Закрытие продажи",
            "Не удалось найти вкладку продажи для закрытия."
        )

    def confirm_loss_sale(self, text):
        message = QMessageBox(self)

        message.setIcon(QMessageBox.Icon.Question)
        message.setWindowTitle("Продажа в убыток")
        message.setText(text)

        message.setStandardButtons(
            QMessageBox.StandardButton.Yes
            | QMessageBox.StandardButton.No
        )

        message.button(
            QMessageBox.StandardButton.Yes
        ).setText("Да")

        message.button(
            QMessageBox.StandardButton.No
        ).setText("Нет")

        message.setDefaultButton(
            QMessageBox.StandardButton.No
        )

        return (
            message.exec()
            == QMessageBox.StandardButton.Yes
        )

    def has_financial_changes(self):
        # Удалены ранее сохранённые позиции.
        if self.pending_deleted_sale_item_ids:
            return True

        for row in range(self.items_table.rowCount()):
            values = self.existing_item_values.get(row)

            # Добавлен новый экземпляр.
            if values is None:
                return True

            # Сравниваем текущие и исходные суммы.
            for column, field in (
                (7, "sale_price"),
                (8, "buyer_shipping"),
                (9, "packaging"),
                (10, "commission"),
            ):
                widget = self.items_table.cellWidget(
                    row,
                    column
                )

                if widget.value() != values[field]:
                    return True

        return False

    def save_sale_changes(self):
        self._sale_save_success = False

        from database.database import get_connection

        connection = get_connection()
        try:
            total_profit = 0

            for row in range(self.items_table.rowCount()):
                instance_id = self.items_table.item(
                    row, 0
                ).data(Qt.UserRole)

                sale_price = self.items_table.cellWidget(
                    row, 7
                ).value()

                buyer_shipping = self.items_table.cellWidget(
                    row, 8
                ).value()

                packaging = self.items_table.cellWidget(
                    row, 9
                ).value()

                commission = self.items_table.cellWidget(
                    row, 10
                ).value()

                result = connection.execute(
                    """
                    SELECT purchase_price, purchase_shipping
                    FROM instances
                    WHERE id = ?
                    """,
                    (instance_id,)
                ).fetchone()

                if result is None:
                    raise ValueError(
                        f"Экземпляр №{instance_id} не найден."
                    )

                purchase_price, purchase_shipping = result

                total_profit += calculate_profit(
                    sale_price,
                    buyer_shipping,
                    packaging,
                    commission,
                    purchase_price or 0,
                    purchase_shipping or 0
                )
        finally:
            connection.close()

        if total_profit < 0 and self.has_financial_changes():
            if not self.confirm_loss_sale(
                f"После сохранения изменений общая прибыль "
                f"составит {total_profit:.2f}.\n\n"
                "Сохранить изменения и оставить продажу в убыток?"
            ):
                return
        from models.sale import (
            update_sale,
            update_sale_item,
            remove_sale_item
        )

        sale_date = self.sale_date.date().toString(
            "yyyy-MM-dd"
        )

        comment = self.comment.text().strip()

        try:
            # Сохраняем дату и комментарий
            update_sale(
                self.sale_id,
                sale_date,
                comment
            )
            for sale_item_id in self.pending_deleted_sale_item_ids:
                remove_sale_item(
                    sale_item_id
                )
            # Сохраняем финансовые данные позиций
            for row in range(
                self.items_table.rowCount()
            ):
                values = self.existing_item_values.get(
                    row
                )

                if values is None:
                    instance_id = self.items_table.item(
                        row,
                        0
                    ).data(
                        Qt.UserRole
                    )

                    sale_price_widget = self.items_table.cellWidget(
                        row,
                        7
                    )
                    buyer_shipping_widget = self.items_table.cellWidget(
                        row,
                        8
                    )
                    packaging_widget = self.items_table.cellWidget(
                        row,
                        9
                    )
                    commission_widget = self.items_table.cellWidget(
                        row,
                        10
                    )

                    if (
                        instance_id is None
                        or sale_price_widget is None
                        or buyer_shipping_widget is None
                        or packaging_widget is None
                        or commission_widget is None
                    ):
                        continue

                    from models.sale import add_sale_item

                    add_sale_item(
                        self.sale_id,
                        instance_id,
                        sale_price_widget.value(),
                        buyer_shipping_widget.value(),
                        packaging_widget.value(),
                        commission_widget.value()
                    )

                    continue

                sale_item_id = values["sale_item_id"]

                sale_price_widget = self.items_table.cellWidget(
                    row,
                    7
                )

                buyer_shipping_widget = self.items_table.cellWidget(
                    row,
                    8
                )

                packaging_widget = self.items_table.cellWidget(
                    row,
                    9
                )

                commission_widget = self.items_table.cellWidget(
                    row,
                    10
                )

                if (
                    sale_price_widget is None
                    or buyer_shipping_widget is None
                    or packaging_widget is None
                    or commission_widget is None
                ):
                    continue

                update_sale_item(
                    sale_item_id,
                    sale_price_widget.value(),
                    buyer_shipping_widget.value(),
                    packaging_widget.value(),
                    commission_widget.value()
                )

            QMessageBox.information(
                self,
                "Сохранение",
                "Изменения сохранены."
            )

        except Exception as error:
            QMessageBox.critical(
                self,
                "Ошибка",
                str(error)
            )
        else:
            self.edit_mode = False
            self.sale_completed = True

            self.instance_search.clear()
            self.load_sale()

            self._sale_save_success = True

    def complete_sale(self):
        self._sale_save_success = False
        if self.sale_completed:
            return

        if self.items_table.rowCount() == 0:
            QMessageBox.warning(
                self,
                "Продажа",
                "Добавьте хотя бы один экземпляр."
            )
            return

        sale_date = self.sale_date.date().toString(
            "yyyy-MM-dd"
        )

        comment = self.comment.text().strip()

        items = []

        for row in range(
            self.items_table.rowCount()
        ):
            instance_id = self.items_table.item(
                row,
                0
            ).data(
                Qt.UserRole
            )

            sale_price = self.items_table.cellWidget(
                row,
                7
            ).value()

            buyer_shipping = self.items_table.cellWidget(
                row,
                8
            ).value()

            packaging = self.items_table.cellWidget(
                row,
                9
            ).value()

            commission = self.items_table.cellWidget(
                row,
                10
            ).value()

            items.append({
                "instance_id": instance_id,
                "sale_price": sale_price,
                "buyer_shipping": buyer_shipping,
                "packaging": packaging,
                "commission": commission
            })

        from models.sale import finalize_sale
        from database.database import get_connection

        connection = get_connection()
        try:
            total_profit = 0

            for item in items:
                cursor = connection.execute(
                    """
                    SELECT purchase_price, purchase_shipping
                    FROM instances
                    WHERE id = ?
                    """,
                    (item["instance_id"],)
                )
                result = cursor.fetchone()

                if result is None:
                    raise ValueError(
                        f"Экземпляр №{item['instance_id']} не найден."
                    )

                purchase_price, purchase_shipping = result

                profit = calculate_profit(
                    item["sale_price"],
                    item["buyer_shipping"],
                    item["packaging"],
                    item["commission"],
                    purchase_price or 0,
                    purchase_shipping or 0
                )

                total_profit += profit
        finally:
            connection.close()

        if total_profit < 0:
            if not self.confirm_loss_sale(
                f"Общая прибыль по продаже составит "
                f"{total_profit:.2f}, то есть будет получен убыток.\n\n"
                "Всё равно завершить продажу?"
            ):
                return

        try:
            sale_id, sale_number = finalize_sale(
                sale_date,
                comment,
                items
            )

            QMessageBox.information(
                self,
                "Продажа",
                f"Продажа №{sale_number} завершена."
            )

            self.sale_id = sale_id
            self.sale_completed = True
            self._sale_save_success = True

            self.load_sale()

            if self.main_window is not None:
                index = self.main_window.tabs.indexOf(self)

                if index >= 0:
                    self.main_window.tabs.setTabText(
                        index,
                        f"Продажа №{sale_number:05d}"
                    )

            self.complete_button.setEnabled(
                False
            )

            self.complete_close_button.setEnabled(
                False
            )

            self.add_item_button.setEnabled(
                False
            )

            self.sale_date.setEnabled(
                False
            )

            self.comment.setReadOnly(
                True
            )

            for row in range(
                self.items_table.rowCount()
            ):
                for column in range(
                    7,
                    11
                ):
                    widget = self.items_table.cellWidget(
                        row,
                        column
                    )

                    if widget is not None:
                        widget.setEnabled(
                            False
                        )

        except Exception as error:
            QMessageBox.critical(
                self,
                "Ошибка",
                str(error)
            )

    def update_totals(self):
        row_count = self.items_table.rowCount()
        self.total_labels[0].setText(f"{row_count}")
        self.total_labels[1].setText("Итого:")
        for column in range(5, 12):
            total = 0
            for row in range(row_count):
                widget = self.items_table.cellWidget(row, column)
                if widget is not None:
                    total += widget.value()
                else:
                    item = self.items_table.item(row, column)
                    if item is not None:
                        item.setTextAlignment(
                            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                        )
                    total += self._item_number(row, column)
            self.total_labels[column].setText(f"{total:,}")
        self.sync_totals_columns()

    def _item_number(self, row, column):
        item = self.items_table.item(
            row,
            column
        )

        if item is None:
            return 0

        text = item.text().strip()

        try:
            return int(text)
        except ValueError:
            return 0