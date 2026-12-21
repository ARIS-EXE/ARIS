import gc
import sys

from PySide6.QtCore import Qt, QLockFile
from PySide6.QtGui import QIcon
from pathlib import Path
from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QMainWindow,
    QTabWidget,
    QTabBar,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QFrame,
    QMessageBox,
    QFileDialog,
)
from app_paths import DB_PATH
from licensing.purchase_info import VK_COMMUNITY_URL
from app_version import APP_VERSION
from backup.restore_transaction import recover_interrupted_restore


app = QApplication(sys.argv)

icon_path = Path(__file__).resolve().parent / "aris.ico"

if icon_path.exists():
    app.setWindowIcon(QIcon(str(icon_path)))


# Блокировка одновременной работы с одной папкой данных
try:
    DB_PATH.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    instance_lock = QLockFile(
        str(DB_PATH.parent / ".aris_instance.lock")
    )

    instance_lock.setStaleLockTime(0)

    if not instance_lock.tryLock(5000):
        QMessageBox.warning(
            None,
            "Запуск ARIS",
            "Не удалось получить эксклюзивный "
            "доступ к папке данных.\n\n"
            "Возможно, ARIS уже запущен."
        )

        sys.exit(1)

    # Восстановление после аварийного завершения
    recovered = recover_interrupted_restore(
        DB_PATH.parent
    )

    if recovered:
        QMessageBox.information(
            None,
            "Восстановление ARIS",
            "Обнаружено незавершённое "
            "восстановление резервной копии.\n\n"
            "Исходные данные успешно восстановлены."
        )

except Exception as error:
    QMessageBox.critical(
        None,
        "Ошибка запуска ARIS",
        "Не удалось безопасно подготовить "
        "данные программы.\n\n"
        f"{error}"
    )

    sys.exit(1)
from database.database import initialize_database
from ui.product_card import ProductCard
from ui.instance_card import InstanceCard
from ui.inventory import Inventory
from ui.categories import Categories
from ui.sale_card import SaleCard
from ui.purchase_card import PurchaseCard
from ui.purchases_journal import PurchasesJournal
from ui.trash import Trash
from ui.dashboard import Dashboard
from ui.account_page import AccountPage
from backup.backup_settings_dialog import BackupSettingsDialog
from backup.backup_manager import create_automatic_backup
from ui.settings import SettingsDialog
class HighlightTabBar(QTabBar):
    def paintEvent(self, event):
        super().paintEvent(event)

        index = self.currentIndex()

        if index < 0:
            return

        rect = self.tabRect(index)

        from PySide6.QtGui import QPainter, QPen

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        pen = QPen(Qt.GlobalColor.blue, 1)
        painter.setPen(pen)

        painter.drawLine(
            rect.left() + 6,
            rect.bottom() - 2,
            rect.right() - 6,
            rect.bottom() - 2
        )
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()

        self.setWindowTitle("ARIS - Управление товарами, закупками и продажами")

        try:
            create_automatic_backup()
        except Exception as error:
            print(
                f"Automatic backup error: {error}"
            )

        self.resize(1200, 750)

        self.tabs = QTabWidget()
        self.tabs.setTabBar(HighlightTabBar())
        self.setCentralWidget(self.tabs)
        self.tabs.setTabsClosable(True)

        self.tab_history = []

        self.tabs.tabCloseRequested.connect(
            self.close_tab
        )
        self.tabs.currentChanged.connect(
            self.refresh_current_tab
        )
        # Главная
        main_tab = QWidget()
        main_layout = QHBoxLayout(main_tab)

        left_layout = QVBoxLayout()
        right_layout = QVBoxLayout()

        title = QLabel("ARIS")
        title.setStyleSheet(
            "font-size: 28px; font-weight: bold;"
        )

        left_layout.addWidget(title)

        account_button = QPushButton(
            "Аккаунт и подписка"
        )
        account_button.setFixedWidth(180)
        account_button.clicked.connect(
            self.open_account
        )

        left_layout.addWidget(account_button)

        left_layout.addStretch(1)

        new_product_button = QPushButton(
            "+ Новый товар"
        )
        new_product_button.setFixedWidth(180)
        new_product_button.clicked.connect(
            self.open_new_product
        )

        new_sale_button = QPushButton(
            "+ Продажа"
        )
        new_sale_button.setFixedWidth(180)
        new_sale_button.clicked.connect(
            self.open_new_sale
        )
        new_purchase_button = QPushButton(
            "+ Закупка"
        )
        new_purchase_button.setFixedWidth(180)
        new_purchase_button.clicked.connect(
            self.open_new_purchase
        )
        left_layout.addWidget(new_product_button)
        left_layout.addWidget(new_sale_button)
        left_layout.addWidget(new_purchase_button)

        left_layout.addStretch(1)

        sections_label = QLabel("Разделы")
        left_layout.addWidget(sections_label)

        inventory_button = QPushButton("Склад")
        categories_button = QPushButton("Категории")
        sales_journal_button = QPushButton("Журнал продаж")
        purchases_journal_button = QPushButton("Журнал закупок")
        deleted_button = QPushButton("Корзина")
        inventory_button.clicked.connect(self.open_inventory)
        categories_button.clicked.connect(self.open_categories)
        sales_journal_button.clicked.connect(self.open_sales_journal)
        purchases_journal_button.clicked.connect(self.open_purchases_journal)
        deleted_button.clicked.connect(self.open_deleted)
        inventory_button.setFixedWidth(180)
        categories_button.setFixedWidth(180)
        sales_journal_button.setFixedWidth(180)
        purchases_journal_button.setFixedWidth(180)
        deleted_button.setFixedWidth(180)

        left_layout.addWidget(inventory_button)
        left_layout.addWidget(categories_button)
        left_layout.addWidget(sales_journal_button)
        left_layout.addWidget(purchases_journal_button)
        left_layout.addWidget(deleted_button)

        left_layout.addStretch(1)
        analytics_button = QPushButton("Аналитика")
        settings_button = QPushButton("Настройки")
        analytics_button.setFixedWidth(180)
        analytics_button.clicked.connect(self.open_analytics)
        settings_button.setFixedWidth(180)
        settings_button.clicked.connect(
            self.open_settings
        )
        left_layout.addWidget(analytics_button)
        left_layout.addWidget(settings_button)

        main_layout.addLayout(left_layout, 0)
        self.dashboard = Dashboard()
        right_layout.addWidget(self.dashboard)

        version_label = QLabel(
            f'<a href="{VK_COMMUNITY_URL}" '
            'style="color: #5185c9; text-decoration: none;">'
            'ARIS ВКонтакте</a>'
            f'  |  Версия {APP_VERSION}  Prod. by Iev37'
        )

        version_label.setTextFormat(
            Qt.TextFormat.RichText
        )

        version_label.setOpenExternalLinks(True)

        version_label.setAlignment(
            Qt.AlignmentFlag.AlignRight
        )

        version_label.setStyleSheet(
            "color: #999999; font-size: 11px;"
        )

        right_layout.addWidget(version_label)

        main_layout.addLayout(right_layout, 1)
        self.tabs.addTab(main_tab, "Главная")
        self.tabs.tabBar().setTabButton(
            0,
            QTabBar.RightSide,
            None
        )

    def open_product_card(
        self,
        product_id,
        allow_deleted=False
    ):
        # Если карточка уже открыта — просто переключаемся на неё.
        for index in range(self.tabs.count()):
            widget = self.tabs.widget(index)

            if (
                isinstance(widget, ProductCard)
                and widget.product_id == product_id
                and widget.allow_deleted == allow_deleted
            ):
                self.tabs.setCurrentIndex(index)
                return

        # Карточка ещё не открыта — создаём новую вкладку.
        product_tab = ProductCard(
            product_id,
            allow_deleted=allow_deleted
        )

        product_name = product_tab.name.text().strip()

        if product_id is not None:
            tab_title = product_name or "Карточка товара"
        else:
            tab_title = "Новый товар"

        tab_index = self.tabs.addTab(
            product_tab,
            tab_title
        )

        self.tabs.setCurrentIndex(tab_index)

        product_tab.destroyed.connect(
            self.refresh_inventory
        )
    def open_deleted_product(self, product_id):
        self.open_product_card(
            product_id,
            allow_deleted=True
        )

    def activate_open_document(
        self,
        card_class,
        id_attribute,
        document_id,
        editing_requested
    ):
        if document_id is None:
            return False

        for index in range(self.tabs.count()):
            widget = self.tabs.widget(index)

            if not isinstance(widget, card_class):
                continue

            if getattr(widget, id_attribute, None) != document_id:
                continue

            if isinstance(widget, SaleCard):
                is_editing = widget.edit_mode
            else:
                is_editing = not widget.read_only

            # Если открыт просмотр, но запрошено
            # редактирование, заменяем вкладку.
            if editing_requested and not is_editing:
                self.close_tab(index)
                widget.deleteLater()
                return False

            # Документ уже открыт.
            self.tabs.setCurrentIndex(index)
            return True

        return False

    def open_sale(
        self,
        sale_id,
        edit_mode=False
    ):
        if self.activate_open_document(
            SaleCard,
            "sale_id",
            sale_id,
            edit_mode
        ):
            return

        sale_tab = SaleCard(
            sale_id,
            edit_mode,
            self
        )

        sale_number = "Продажа"

        if sale_id is not None:
            from models.sale import get_sale

            sale = get_sale(
                sale_id
            )

            if sale is not None:
                sale_number = (
                    f"Продажа №{sale[1]:05d}"
                )

        tab_index = self.tabs.addTab(
            sale_tab,
            sale_number
        )

        self.tabs.setCurrentIndex(
            tab_index
        )

    def open_new_sale(self):
        sale_tab = SaleCard(
            main_window=self
        )

        tab_index = self.tabs.addTab(
            sale_tab,
            "Новая продажа"
        )

        self.tabs.setCurrentIndex(
            tab_index
        )

    def sell_instance(self, instance_id):
        sale_tab = SaleCard(
            main_window=self
        )

        if not sale_tab.add_instance_by_id(instance_id):
            sale_tab.deleteLater()
            return

        tab_index = self.tabs.addTab(
            sale_tab,
            "Новая продажа"
        )

        self.tabs.setCurrentIndex(tab_index)

    def open_new_purchase(self):
        purchase_tab = PurchaseCard(self)

        tab_index = self.tabs.addTab(
            purchase_tab,
            "Новая закупка"
        )

        self.tabs.setCurrentIndex(
            tab_index
        )

    def open_purchase(self, purchase_id, read_only=False):
        if self.activate_open_document(
            PurchaseCard,
            "purchase_id",
            purchase_id,
            not read_only
        ):
            return

        purchase_tab = PurchaseCard(
            self,
            purchase_id=purchase_id,
            read_only=read_only
        )

        from models.purchase import get_purchases

        purchase_number = next(
            (
                item[1]
                for item in get_purchases()
                if item[0] == purchase_id
            ),
            None
        )

        title = (
            f"Закупка №{purchase_number}"
            if purchase_number is not None
            else f"Закупка ID {purchase_id}"
        )

        tab_index = self.tabs.addTab(
            purchase_tab,
            title
        )

        self.tabs.setCurrentIndex(tab_index)

    def open_purchase_for_instance(self, instance_id):
        from models.instance import get_instance

        instance = get_instance(instance_id)

        if instance is None or instance[9]:
            QMessageBox.warning(
                self,
                "Ошибка",
                "Экземпляр не найден или удалён."
            )
            return

        purchase_tab = PurchaseCard(self)
        purchase_tab.add_instance_to_purchase(instance_id)

        tab_index = self.tabs.addTab(
            purchase_tab,
            "Новая закупка"
        )

        self.tabs.setCurrentIndex(tab_index)

    def add_placeholder_tab(self, name):
        tab = QWidget()
        layout = QVBoxLayout(tab)

        label = QLabel(f"Раздел «{name}»")
        label.setStyleSheet("font-size: 22px;")

        layout.addWidget(label)
        layout.addStretch()

        self.tabs.addTab(tab, name)

    def open_instance_card(self, instance_id):
        # Если карточка экземпляра уже открыта —
        # просто переключаемся на неё.
        for index in range(self.tabs.count()):
            widget = self.tabs.widget(index)

            if (
                isinstance(widget, InstanceCard)
                and widget.instance_id == instance_id
            ):
                self.tabs.setCurrentIndex(index)
                return

        # Карточка ещё не открыта — создаём новую вкладку.
        instance_tab = InstanceCard(instance_id)

        instance_number = (
            instance_tab.internal_number.text().strip()
        )

        if instance_number:
            tab_title = f"Экземпляр №{instance_number}"
        else:
            tab_title = "Экземпляр"

        tab_index = self.tabs.addTab(
            instance_tab,
            tab_title
        )

        self.tabs.setCurrentIndex(tab_index)

    def copy_product_card(self, product_id):
        source = ProductCard(product_id)
        copy = ProductCard()

        copy.manufacturer.setText(source.manufacturer.text())
        copy.part_number.setText(source.part_number.text())
        copy.name.setText(source.name.text())
        copy.category_id = source.category_id
        copy.category.setText(source.category.text())
        copy.description.setPlainText(source.description.toPlainText())
        copy.manufacturer_price.setValue(source.manufacturer_price.value())
        copy.notes.setPlainText(source.notes.toPlainText())
        copy.packaging.setValue(source.packaging.value())
        copy.buyer_shipping.setValue(source.buyer_shipping.value())

        delivery_allowed, formula_allowed = (
            copy.refresh_premium_access()
        )

        # Копирование способа доставки
        if delivery_allowed:
            delivery_id = source.delivery_option.currentData()
        else:
            delivery_id = None

        delivery_index = copy.delivery_option.findData(
            delivery_id
        )

        copy.delivery_option.setCurrentIndex(
            max(0, delivery_index)
        )

        # Копирование настроек комиссии
        commission_type = source.commission_type.currentData()
        commission_value = source.commission_value.value()

        if commission_type == "formula" and not formula_allowed:
            commission_type = "percent"
            commission_value = 0

        commission_index = copy.commission_type.findData(
            commission_type
        )

        if commission_index >= 0:
            copy.commission_type.setCurrentIndex(
                commission_index
            )

        copy.commission_value.setValue(
            commission_value
        )

        # Штрихкод и фотографию не копируем.
        copy.barcode.clear()

        index = self.tabs.addTab(copy, "Копия товара")
        self.tabs.setCurrentIndex(index)

        copy.destroyed.connect(self.refresh_inventory)

    def open_new_product(self):
        current_widget = self.tabs.currentWidget()

        if current_widget is not None:
            if current_widget in self.tab_history:
                self.tab_history.remove(current_widget)

            self.tab_history.append(current_widget)

        product_tab = ProductCard()

        tab_index = self.tabs.addTab(
            product_tab,
            "Новый товар"
        )

        self.tabs.setCurrentIndex(tab_index)

        product_tab.destroyed.connect(
            self.refresh_inventory
        )

    def create_backup(self):
        from backup.backup_manager import create_backup

        try:
            backup_path = create_backup()

            QMessageBox.information(
                self,
                "Резервное копирование",
                f"Резервная копия создана:\n\n{backup_path}"
            )

        except Exception as error:
            QMessageBox.critical(
                self,
                "Ошибка",
                f"Не удалось создать резервную копию:\n\n{error}"
            )

    def open_backup_settings(self):
        dialog = BackupSettingsDialog(self)
        dialog.exec()

    def open_settings(self):
        dialog = SettingsDialog(self)
        dialog.exec()

    def restore_backup(self):
        from backup.backup_settings import load_settings

        settings = load_settings()
        backup_folder = settings["backup_folder"]

        backup_path, _ = QFileDialog.getOpenFileName(
            self,
            "Выберите резервную копию",
            backup_folder,
            "Резервные копии (*.zip)"
        )

        if not backup_path:
            return

        dialog = QMessageBox(self)
        dialog.setIcon(QMessageBox.Icon.Warning)
        dialog.setWindowTitle("Восстановление")

        dialog.setText(
            "Восстановить данные из выбранной "
            "резервной копии?\n\n"
            "Текущее сохранённое состояние перед "
            "восстановлением будет автоматически "
            "сохранено."
        )

        dialog.setInformativeText(
            "Все открытые вкладки будут закрыты.\n"
            "Несохранённые изменения будут потеряны.\n\n"
            "После восстановления необходимо "
            "запустить ARIS заново."
        )

        continue_button = dialog.addButton(
            "Продолжить",
            QMessageBox.ButtonRole.YesRole
        )

        cancel_button = dialog.addButton(
            "Отменить",
            QMessageBox.ButtonRole.NoRole
        )

        dialog.setDefaultButton(cancel_button)
        dialog.setEscapeButton(cancel_button)

        dialog.exec()

        if dialog.clickedButton() != continue_button:
            return

        self.pending_restore_path = backup_path

        QApplication.instance().exit(0)

    def close_tab(self, index):
        if index == 0:
            return

        current_widget = self.tabs.widget(index)

        # Удаляем закрываемую вкладку из истории
        if current_widget in self.tab_history:
            self.tab_history.remove(current_widget)

        # Находим последнюю открытую вкладку из истории
        previous_widget = None

        for widget in reversed(self.tab_history):
            if self.tabs.indexOf(widget) >= 0:
                previous_widget = widget
                break

        # Закрываем вкладку
        self.tabs.removeTab(index)

        if isinstance(current_widget, AccountPage):
            current_widget.deleteLater()

        # Активируем последнюю вкладку из истории
        if previous_widget is not None:
            previous_index = self.tabs.indexOf(
                previous_widget
            )

            if previous_index >= 0:
                self.tabs.setCurrentIndex(
                    previous_index
                )
    def open_section(self, title, widget_factory):
        for index in range(self.tabs.count()):
            if self.tabs.tabText(index) == title:
                self.tabs.setCurrentIndex(index)
                return

        tab = widget_factory()
        index = self.tabs.addTab(tab, title)
        self.tabs.setCurrentIndex(index)
    def open_inventory(self):
        self.open_section(
            "Склад",
            lambda: Inventory(self)
        )
    def open_inventory_by_category(self, category_id):
        self.open_inventory()

        widget = self.tabs.currentWidget()

        if isinstance(widget, Inventory):
            widget.category_filter_id = category_id
            widget.load_products()

    def open_account(self):
        self.open_section(
            "Аккаунт и подписка",
            AccountPage
        )

    def open_analytics(self):
        from ui.analytics_page import AnalyticsPage

        self.open_section(
            "Аналитика",
            AnalyticsPage
        )

    def open_categories(self):
        self.open_section(
            "Категории",
            Categories
        )
    def open_sales_journal(self):
        from ui.sales_journal import SalesJournal

        self.open_section(
            "Журнал продаж",
            SalesJournal
        )
    def open_purchases_journal(self):
        self.open_section(
            "Журнал закупок",
            lambda: PurchasesJournal(self)
        )
    def open_deleted(self):
        self.open_section(
            "Корзина",
            lambda: Trash(self)
        )
    def refresh_inventory(self):
        for index in range(self.tabs.count()):
            widget = self.tabs.widget(index)

            if isinstance(widget, Inventory):
                widget.load_products()
                return

    def refresh_after_return(self, sale_id):
        from ui.sales_journal import SalesJournal

        for index in range(self.tabs.count()):
            widget = self.tabs.widget(index)

            if isinstance(widget, SalesJournal):
                widget.load_sales()
                widget.load_returns()

            elif isinstance(widget, SaleCard):
                if (
                    widget.sale_id == sale_id
                    and not widget.edit_mode
                ):
                    widget.load_sale()

        self.refresh_inventory()
        self.dashboard.refresh()

    def refresh_current_tab(self, index):
        widget = self.tabs.widget(index)

        if index == 0:
            self.dashboard.refresh()
        if isinstance(widget, InstanceCard):
            if not widget.has_unsaved_changes():
                widget.load_instance()

        elif isinstance(widget, ProductCard):
            if widget.product_id is not None:
                if not widget.has_unsaved_changes():
                    widget.load_product()

                widget.load_instances()

        elif isinstance(widget, Inventory):
            widget.restore_expanded_state()
        elif isinstance(widget, SaleCard):
            widget.refresh_available_instances()
        elif hasattr(widget, "load_purchases"):
            widget.load_purchases()

        elif hasattr(widget, "load_sales"):
            widget.load_sales()

            if hasattr(widget, "load_returns"):
                widget.load_returns()

        elif hasattr(widget, "load_products"):
            widget.load_products()

        if widget is not None:
            if widget in self.tab_history:
                self.tab_history.remove(widget)

            self.tab_history.append(widget)

from PySide6.QtWidgets import QDialog

from ui.registration_dialog import RegistrationDialog
from licensing.startup import prepare_startup

def request_registration_email():
    dialog = RegistrationDialog()

    if dialog.exec() == QDialog.DialogCode.Accepted:
        return dialog.email

    return None

try:
    if not prepare_startup(
        request_registration_email
    ):
        sys.exit(0)

except Exception as error:
    QMessageBox.critical(
        None,
        "Ошибка запуска ARIS",
        "Не удалось запустить программу.\n\n"
        f"{error}"
    )

    sys.exit(1)

window = MainWindow()
window.pending_restore_path = None
window.show()

exit_code = app.exec()

restore_path = window.pending_restore_path

if restore_path is not None:

    try:
        from shiboken6 import delete, isValid
        from backup.backup_manager import restore_backup

        app.setQuitOnLastWindowClosed(False)

        if isValid(window):
            window.hide()
            delete(window)

        del window

        gc.collect()

        if not instance_lock.isLocked():
            raise RuntimeError(
                "Потеряна блокировка папки данных."
            )

        safety_backup = restore_backup(
            restore_path
        )

        QMessageBox.information(
            None,
            "Восстановление ARIS",
            "Данные успешно восстановлены.\n\n"
            "Страховочная резервная копия:\n"
            f"{safety_backup}\n\n"
            "Запустите программу заново."
        )

        exit_code = 0

    except Exception as error:
        QMessageBox.critical(
            None,
            "Ошибка восстановления",
            "Не удалось восстановить "
            "резервную копию:\n\n"
            f"{error}\n\n"
            "Запустите программу заново."
        )

        exit_code = 1

if instance_lock.isLocked():
    instance_lock.unlock()

sys.exit(exit_code)