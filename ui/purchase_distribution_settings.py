from PySide6.QtCore import QSettings
from models.distribution import (
    EQUAL_FIRST,
    EQUAL_SPREAD,
    PROPORTIONAL,
    MANUAL,
)


DISTRIBUTION_OPTIONS = (
    ("Поровну — остаток первому", EQUAL_FIRST),
    ("Поровну — остаток по экземплярам", EQUAL_SPREAD),
    ("Пропорционально цене производителя", PROPORTIONAL),
    ("Вручную по экземплярам", MANUAL),
)

PRICE_KEY = "purchase/default_price_distribution"
SHIPPING_KEY = "purchase/default_shipping_distribution"


def get_purchase_distribution_defaults():
    settings = QSettings("ARIS", "ARIS")

    allowed = {
        method for _, method in DISTRIBUTION_OPTIONS
    }

    price = settings.value(
        PRICE_KEY,
        PROPORTIONAL,
        type=str
    )

    shipping = settings.value(
        SHIPPING_KEY,
        EQUAL_SPREAD,
        type=str
    )

    if price not in allowed:
        price = PROPORTIONAL

    if shipping not in allowed:
        shipping = EQUAL_SPREAD

    return price, shipping


def save_purchase_distribution_defaults(price, shipping):
    allowed = {
        method for _, method in DISTRIBUTION_OPTIONS
    }

    if price not in allowed or shipping not in allowed:
        raise ValueError(
            "Недопустимый способ распределения."
        )

    settings = QSettings("ARIS", "ARIS")

    settings.setValue(PRICE_KEY, price)
    settings.setValue(SHIPPING_KEY, shipping)