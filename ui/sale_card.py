from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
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
from ui.context_menus import (
    add_open_product_action,
    add_open_instance_action,
    add_open_purchase_action,
)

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

        title = QLabel("Продажа")
        layout.addWidget(title)

        # Номер продажи
        number_layout = QHBoxLayout()

        number_layout.addWidget(
            QLabel("Номер продажи:")
        )

        self.number = QLabel("Новая")

        number_layout.addWidget(
            self.number
        )

        layout.addLayout(
            number_layout
        )

        # Дата
        date_layout = QHBoxLayout()

        date_layout.addWidget(
            QLabel("Дата продажи:")
        )

        self.sale_date = QDateEdit()
        self.sale_date.setDate(
            QDate.currentDate()
        )
        self.sale_date.setCalendarPopup(
            True
        )

        date_layout.addWidget(
            self.sale_date
        )

        layout.addLayout(
            date_layout
        )

        # Комментарий
        comment_layout = QHBoxLayout()

        comment_layout.addWidget(
            QLabel("Комментарий:")
        )

        self.comment = QLineEdit()

        comment_layout.addWidget(
            self.comment
        )

        layout.addLayout(
            comment_layout
        )

        self.items_layout = QVBoxLayout()

        layout.addLayout(
            self.items_layout
        )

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

        layout.addWidget(
            self.items_table
        )

        # Итоги
        self.total_label = QLabel(
            "Итого: продажа 0 | доставка 0 | "
            "упаковка 0 | комиссия 0 | прибыль 0 "
        )

        layout.addWidget(
            self.total_label
        )

        # Кнопки
        self.add_item_button = QPushButton(
            "+ Добавить экземпляр"
        )

        self.complete_button = QPushButton(
            "Завершить продажу"
        )

        if self.edit_mode:
            self.complete_button.setText(
                "Сохранить изменения"
            )

        self.complete_close_button = QPushButton(
            "Завершить и закрыть"
        )

        if self.edit_mode:
            self.complete_close_button.setText(
                "Сохранить и закрыть"
            )

        buttons_layout = QHBoxLayout()

        buttons_layout.addWidget(
            self.add_item_button
        )

        buttons_layout.addWidget(
            self.complete_button
        )

        buttons_layout.addWidget(
            self.complete_close_button
        )

        layout.addLayout(
            buttons_layout
        )

        self.complete_button.clicked.connect(
            self.on_complete_button_clicked
        )

        self.complete_close_button.clicked.connect(
            self.on_complete_and_close
        )

        self.add_item_button.clicked.connect(
            self.add_item
        )

        self.setLayout(
            layout
        )

        # Если открываем существующую продажу —
        # загружаем её данные.
        if self.sale_id is not None:
            self.load_sale()
        else:
            self.add_item_button.setEnabled(
                True
            )
    def eventFilter(self, obj, event):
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
            "profit": profit or 0
        }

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
        sale_price_widget = QSpinBox()

        sale_price_widget.setRange(
            0,
            999999999
        )
        sale_price_widget.setSpecialValueText(" ")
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
        buyer_shipping_widget = QSpinBox()

        buyer_shipping_widget.setRange(
            0,
            999999999
        )
        buyer_shipping_widget.setSpecialValueText(" ")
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
        packaging_widget = QSpinBox()

        packaging_widget.setRange(
            0,
            999999999
        )
        packaging_widget.setSpecialValueText(" ")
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
        commission_widget = QSpinBox()

        commission_widget.setRange(
            0,
            999999999
        )
        commission_widget.setSpecialValueText(" ")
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
            current_row=row:
            self.update_existing_item_profit(
                current_row
            )
        )

        buyer_shipping_widget.valueChanged.connect(
            lambda value,
            current_row=row:
            self.update_existing_item_profit(
                current_row
            )
        )

        packaging_widget.valueChanged.connect(
            lambda value,
            current_row=row:
            self.update_existing_item_profit(
                current_row
            )
        )

        commission_widget.valueChanged.connect(
            lambda value,
            current_row=row:
            self.update_existing_item_profit(
                current_row
            )
        )

        # Прибыль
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

    def add_item(self):
        from PySide6.QtWidgets import (
            QDialog,
            QVBoxLayout,
            QLineEdit,
            QPushButton
        )

        dialog = QDialog(self)

        layout = QVBoxLayout()

        search_input = QLineEdit()

        search_input.setPlaceholderText(
            "Штрихкод, артикул, название, № экземпляра..."
        )

        layout.addWidget(
            search_input
        )

        search_button = QPushButton(
            "Поиск"
        )

        layout.addWidget(
            search_button
        )

        results_layout = QVBoxLayout()

        layout.addLayout(
            results_layout
        )

        search_button.clicked.connect(
            lambda: self.search_instances(
                search_input.text(),
                dialog,
                results_layout
            )
        )

        dialog.setLayout(
            layout
        )

        dialog.setWindowTitle(
            "Добавить экземпляр"
        )

        dialog.exec()

    def add_instance_by_id(self, instance_id):
        from models.instance import get_instance_for_sale

        result = get_instance_for_sale(instance_id)

        if result is None:
            QMessageBox.warning(
                self,
                "Экземпляр недоступен",
                "Экземпляр не найден или уже выбыл со склада."
            )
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

        return True

    def search_instances(
        self,
        search_text,
        dialog,
        results_layout
    ):
        while results_layout.count():
            item = results_layout.takeAt(0)
            widget = item.widget()

            if widget is not None:
                widget.deleteLater()

        from models.instance import search_instances

        results = search_instances(
            search_text.strip()
        )

        for result in results:
            button = QPushButton(
                f"№{result[2]} | "
                f"{result[3] or ''} | "
                f"{result[4] or ''} | "
                f"{result[5]}"
            )

            button.clicked.connect(
                lambda checked=False,
                instance_id=result[0],
                product_id=result[1],
                internal_number=result[2],
                manufacturer=result[3],
                part_number=result[4],
                product_name=result[5],
                barcode=result[6],
                purchase_price=result[8],
                purchase_shipping=result[9],
                default_buyer_shipping=result[10],
                default_packaging=result[11],
                default_delivery_option_id=result[12],
                default_commission_type=result[13],
                default_commission_value=result[14]:
                self.select_instance(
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
                    default_commission_value,
                    dialog
                )
            )

            results_layout.addWidget(button)
    def show_item_context_menu(self, position):
        item = self.items_table.itemAt(position)

        if item is None:
            return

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

        if (
            self.edit_mode
            or (
                self.sale_id is None
                and not self.sale_completed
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

        if delete_action is not None and action == delete_action:
            self.items_table.selectRow(row)

            if self.sale_id is not None:
                self.remove_existing_item()
            else:
                self.remove_selected_item()

    def remove_selected_item(self):
        row = self.items_table.currentRow()

        if row < 0:
            return

        instance_id = self.items_table.item(
            row,
            0
        ).data(
            Qt.UserRole
        )

        self.selected_instance_ids.discard(
            instance_id
        )

        answer = QMessageBox.question(
            self,
            "Удаление",
            "Удалить экземпляр из продажи?"
        )

        if answer != QMessageBox.Yes:
            return

        self.items_table.removeRow(
            row
        )

        self.update_totals()
    def remove_existing_item(self):
        row = self.items_table.currentRow()

        if row < 0:
            return

        values = self.existing_item_values.get(
            row
        )

        if values is None:
            return

        answer = QMessageBox.question(
            self,
            "Удаление",
            "Удалить экземпляр из продажи?"
        )

        if answer != QMessageBox.Yes:
            return

        sale_item_id = values["sale_item_id"]

        self.pending_deleted_sale_item_ids.add(
            sale_item_id
        )

        self.items_table.removeRow(
            row
        )

        # Перестраиваем соответствие строк и позиций продажи.
        new_values = {}

        for old_row, old_values in self.existing_item_values.items():
            if old_row == row:
                continue

            if old_row > row:
                new_row = old_row - 1
            else:
                new_row = old_row

            new_values[new_row] = old_values

        self.existing_item_values = new_values

        self.update_totals()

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
        default_commission_value,
        dialog=None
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

        self.commission_manual = False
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

        sale_price = QSpinBox()

        sale_price.setRange(
            0,
            999999999
        )
        sale_price.setSpecialValueText(" ")
        self.items_table.setCellWidget(
            row,
            7,
            sale_price
        )
        delivery_shipping = None
        delivery_packaging = None

        if default_delivery_option_id is not None:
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
        buyer_shipping = QSpinBox()

        buyer_shipping.setRange(
            0,
            999999999
        )
        buyer_shipping.setSpecialValueText(" ")
        buyer_shipping.setValue(
            delivery_shipping or 0
        )

        self.items_table.setCellWidget(
            row,
            8,
            buyer_shipping
        )

        packaging = QSpinBox()

        packaging.setRange(
            0,
            999999999
        )
        packaging.setSpecialValueText(" ")
        packaging.setValue(
            delivery_packaging or 0
        )

        self.items_table.setCellWidget(
            row,
            9,
            packaging
        )

        commission = QSpinBox()

        commission.setProperty(
            "manual",
            False
        )

        commission.setRange(
            0,
            999999999
        )
        commission.setSpecialValueText(" ")
        self.items_table.setCellWidget(
            row,
            10,
            commission
        )

        commission.editingFinished.connect(
            lambda: setattr(
                self,
                "commission_manual",
                True
            )
        )



        commission.setProperty("warning_shown", False)

        def update_commission(value):

            if commission.property("manual"):
                return

            # Пока цена продажи не введена — не рассчитываем комиссию.
            if value <= 0:
                commission.clear()
                return

            if default_commission_type == "percent":
                result = (
                    value * (default_commission_value or 0) / 100
                )

            elif default_commission_type == "fixed":
                result = default_commission_value or 0

            elif default_commission_type == "formula":
                if not commission_formula:
                    commission.clear()

                    if not commission.property("warning_shown"):
                        commission.setProperty("warning_shown", True)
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
                    commission.clear()

                    if not commission.property("warning_shown"):
                        commission.setProperty("warning_shown", True)
                        QMessageBox.warning(
                            self,
                            "Ошибка расчёта комиссии",
                            f"Формула: {commission_formula}\n\n"
                            f"Причина: {error}\n\n"
                            "Введите комиссию вручную."
                        )
                    return

            else:
                commission.clear()
                return

            commission.setValue(max(0, round(result)))

        sale_price.valueChanged.connect(update_commission)

        sale_price.valueChanged.connect(update_commission)

        commission.editingFinished.connect(
            lambda: commission.setProperty(
                "manual",
                True
            )
        )

        sale_price.valueChanged.connect(
            lambda: (
                self.update_profit(
                    row,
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
                    row,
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
                    row,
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
                    row,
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

        if dialog is not None:
            dialog.accept()

    def update_existing_item_profit(
        self,
        row
    ):
        values = self.existing_item_values.get(
            row
        )

        if values is None:
            return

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
            return

        current_sale_price = sale_price_widget.value()
        current_buyer_shipping = buyer_shipping_widget.value()
        current_packaging = packaging_widget.value()
        current_commission = commission_widget.value()

        # Прибыль корректируем относительно
        # уже сохранённой прибыли.
        #
        # Доставка покупателя не входит в прибыль:
        # она оплачивается покупателем и исключается
        # из суммы продажи.
        profit = (
            values["profit"]
            + (
                current_sale_price
                - values["sale_price"]
            )
            - (
                current_buyer_shipping
                - values["buyer_shipping"]
            )
            - (
                current_packaging
                - values["packaging"]
            )
            - (
                current_commission
                - values["commission"]
            )
        )

        self.items_table.setItem(
            row,
            11,
            QTableWidgetItem(
                str(profit)
            )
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

    def save_sale_changes(self):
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

        if total_profit < 0:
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
                    print(
                        "ADD SALE ITEM:",
                        self.sale_id,
                        instance_id,
                        sale_price_widget.value()
                    )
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

            self.sale_completed = True
            self._sale_save_success = True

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
        total_sale = 0
        total_shipping = 0
        total_packaging = 0
        total_commission = 0
        total_profit = 0

        if self.items_table.rowCount() == 0:
            self.total_label.setText(
                "Итого: продажа 0 | доставка 0 | "
                "упаковка 0 | комиссия 0 | прибыль 0 "
            )
            return

        for row in range(
            self.items_table.rowCount()
        ):
            # Для существующей продажи значения являются
            # обычными QTableWidgetItem.
            sale_widget = self.items_table.cellWidget(
                row,
                7
            )

            shipping_widget = self.items_table.cellWidget(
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

            if sale_widget is not None:
                total_sale += sale_widget.value()
            else:
                total_sale += self._item_number(
                    row,
                    7
                )

            if shipping_widget is not None:
                total_shipping += shipping_widget.value()
            else:
                total_shipping += self._item_number(
                    row,
                    8
                )

            if packaging_widget is not None:
                total_packaging += packaging_widget.value()
            else:
                total_packaging += self._item_number(
                    row,
                    9
                )

            if commission_widget is not None:
                total_commission += commission_widget.value()
            else:
                total_commission += self._item_number(
                    row,
                    10
                )

            profit_item = self.items_table.item(
                row,
                11
            )

            if profit_item is not None:
                total_profit += self._item_number(
                    row,
                    11
                )

        self.total_label.setText(
            f"Итого: продажа {total_sale} | "
            f"доставка {total_shipping} | "
            f"упаковка {total_packaging} | "
            f"комиссия {total_commission} | "
            f"прибыль {total_profit} "
        )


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