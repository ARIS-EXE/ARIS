from PySide6.QtWidgets import (
    QMenu,
    QInputDialog,
    QMessageBox,
    QDialog,
    QVBoxLayout,
    QLabel,
    QLineEdit,
    QDialogButtonBox
)
from models.instance import write_off_instance
from models.purchase import get_purchase_id_by_instance
from models.sale import get_sale_id_by_instance



def show_instance_menu(
    parent,
    global_position,
    main_window,
    instance_id,
    product_id=None,
    status=None,
    show_product_action=True
):
    menu = QMenu(parent)

    if show_product_action and product_id is not None:
        add_open_product_action(
            menu,
            main_window,
            product_id
        )

    add_open_instance_action(
        menu,
        main_window,
        instance_id
    )

    menu.addSeparator()

    add_purchase_instance_action(
        menu,
        main_window,
        instance_id,
        status
    )

    add_sell_instance_action(
        menu,
        main_window,
        instance_id,
        status
    )

    add_open_sale_action(
        menu,
        main_window,
        instance_id,
        status
    )
    add_write_off_action(
        menu=menu,
        parent=parent,
        instance_id=instance_id,
        status=status,
        on_success=lambda: main_window.refresh_current_tab(
            main_window.tabs.currentIndex()
        )
    )
    menu.exec(global_position)

def add_open_product_action(
    menu,
    main_window,
    product_id,
    allow_deleted=False
):
    action = menu.addAction("Открыть карточку товара")
    action.triggered.connect(
        lambda: main_window.open_product_card(
            int(product_id),
            allow_deleted=allow_deleted
        )
    )
    return action

def add_open_instance_action(menu, main_window, instance_id):
    action = menu.addAction("Открыть карточку экземпляра")

    action.triggered.connect(
        lambda: main_window.open_instance_card(int(instance_id))
    )

    return action

def get_required_reason(
    parent,
    title,
    label_text,
    warning_text
):
    dialog = QDialog(parent)
    dialog.setWindowTitle(title)
    dialog.setMinimumWidth(350)

    layout = QVBoxLayout(dialog)

    layout.addWidget(QLabel(label_text))

    reason_input = QLineEdit()
    layout.addWidget(reason_input)

    buttons = QDialogButtonBox(
        QDialogButtonBox.StandardButton.Ok
        | QDialogButtonBox.StandardButton.Cancel
    )

    buttons.button(
        QDialogButtonBox.StandardButton.Ok
    ).setText("ОК")

    buttons.button(
        QDialogButtonBox.StandardButton.Cancel
    ).setText("Отмена")

    layout.addWidget(buttons)

    def accept_reason():
        if not reason_input.text().strip():
            QMessageBox.warning(
                dialog,
                "Ошибка",
                warning_text
            )

            reason_input.setFocus()
            return

        dialog.accept()

    buttons.accepted.connect(accept_reason)
    buttons.rejected.connect(dialog.reject)

    reason_input.setFocus()

    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None

    return reason_input.text().strip()

def write_off_instance_with_dialog(
    parent,
    instance_id,
    on_success=None
):
    comment = get_required_reason(
        parent,
        "Списание экземпляра",
        "Причина списания:",
        "Причина списания обязательна."
    )

    if comment is None:
        return False

    try:
        write_off_instance(
            int(instance_id),
            comment
        )

    except Exception as error:
        QMessageBox.warning(
            parent,
            "Ошибка",
            str(error)
        )
        return False

    if on_success is not None:
        on_success()

    return True


def add_write_off_action(
    menu,
    parent,
    instance_id,
    status,
    on_success=None
):
    if status != "in_stock":
        return None

    action = menu.addAction(
        "Списать экземпляр"
    )

    action.triggered.connect(
        lambda: write_off_instance_with_dialog(
            parent,
            instance_id,
            on_success
        )
    )

    return action
def add_sell_instance_action(
    menu,
    main_window,
    instance_id,
    status
):
    if status != "in_stock":
        return None

    action = menu.addAction("Продать")

    action.triggered.connect(
        lambda: main_window.sell_instance(
            int(instance_id)
        )
    )

    return action


def add_open_sale_action(
    menu,
    main_window,
    instance_id,
    status
):
    if status != "sold":
        return None

    sale_id = get_sale_id_by_instance(instance_id)

    return add_open_sale_by_id_action(
        menu,
        main_window,
        sale_id
    )

def add_purchase_instance_action(
    menu,
    main_window,
    instance_id,
    status
):
    if status not in ("in_stock", "sold", "written_off"):
        return None

    purchase_id = get_purchase_id_by_instance(instance_id)

    if purchase_id is not None:
        return add_open_purchase_by_id_action(
            menu,
            main_window,
            purchase_id
        )

    action = menu.addAction("Закупить")

    action.triggered.connect(
        lambda: main_window.open_purchase_for_instance(
            int(instance_id)
        )
    )

    return action

def add_open_purchase_action(menu, main_window, instance_id):
    purchase_id = get_purchase_id_by_instance(instance_id)

    return add_open_purchase_by_id_action(
        menu,
        main_window,
        purchase_id
    )

def add_open_purchase_by_id_action(
    menu,
    main_window,
    purchase_id,
    edit_mode=False
):
    if purchase_id is None:
        return None

    text = (
        "Редактировать документ закупки"
        if edit_mode
        else "Открыть документ закупки"
    )

    action = menu.addAction(text)

    action.triggered.connect(
        lambda: main_window.open_purchase(
            int(purchase_id),
            read_only=not edit_mode
        )
    )

    return action


def add_open_sale_by_id_action(
    menu,
    main_window,
    sale_id,
    edit_mode=False
):
    if sale_id is None:
        return None

    text = (
        "Редактировать документ продажи"
        if edit_mode
        else "Открыть документ продажи"
    )

    action = menu.addAction(text)

    action.triggered.connect(
        lambda: main_window.open_sale(
            int(sale_id),
            edit_mode=edit_mode
        )
    )

    return action

def return_instance_with_dialog(
    parent,
    sale_id,
    instance_id
):
    from models.sale import return_sale_item

    window = parent.window()

    # Не оформляем возврат, пока эта продажа
    # открыта для редактирования.
    for index in range(window.tabs.count()):
        widget = window.tabs.widget(index)

        if (
            getattr(widget, "sale_id", None) == sale_id
            and getattr(widget, "edit_mode", False)
        ):
            QMessageBox.warning(
                parent,
                "Возврат",
                "Сначала завершите редактирование "
                "документа продажи."
            )
            return False

    # Подтверждение возврата.
    message = QMessageBox(parent)

    message.setIcon(QMessageBox.Icon.Question)
    message.setWindowTitle("Возврат")
    message.setText("Вернуть этот экземпляр?")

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

    if message.exec() != QMessageBox.StandardButton.Yes:
        return False

    # Ввод обязательной причины возврата.
    comment = get_required_reason(
        parent,
        "Причина возврата",
        "Укажите причину возврата:",
        "Причина возврата обязательна."
    )

    if comment is None:
        return False

    # Оформляем возврат.
    try:
        return_sale_item(
            sale_id,
            instance_id,
            comment
        )

    except Exception as error:
        QMessageBox.critical(
            parent,
            "Ошибка",
            str(error)
        )
        return False

    # Обновляем интерфейс.
    window.refresh_after_return(sale_id)

    QMessageBox.information(
        parent,
        "Возврат",
        "Экземпляр возвращён на склад."
    )

    return True

def add_returned_instance_sell_action(
    menu,
    main_window,
    instance_id
):
    from models.instance import get_instance_for_sale

    if get_instance_for_sale(instance_id) is None:
        return None

    return add_sell_instance_action(
        menu,
        main_window,
        instance_id,
        "in_stock"
    )