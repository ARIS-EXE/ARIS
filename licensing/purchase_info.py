from uuid import UUID


SUBSCRIPTION_PRICES = {
    3: 490,
    6: 890,
    12: 1490,
}


VK_COMMUNITY_URL = "https://vk.ru/arisexe"

PAYMENT_URL = (
    "https://www.tbank-online.com/rm/"
    "r_EwDkuyvamL.fzkLfMcsGu/tCFJ271827"
)


def get_subscription_price(months):
    """Стоимость подписки в рублях."""

    if (
        type(months) is not int
        or months not in SUBSCRIPTION_PRICES
    ):
        raise ValueError(
            "Некорректный срок подписки"
        )

    return SUBSCRIPTION_PRICES[months]


def format_price(price):
    """Отображение стоимости в рублях."""

    return f"{price:,}".replace(",", " ") + " ₽"


def subscription_plan_label(months):
    """Название тарифа с указанием стоимости."""

    price = get_subscription_price(months)

    word = "месяца" if months == 3 else "месяцев"

    return (
        f"{months} {word} — "
        f"{format_price(price)}"
    )


def get_payment_id(request_id):
    """Короткий идентификатор оплаты по ID запроса."""

    parsed = UUID(request_id)

    if parsed.version != 4:
        raise ValueError(
            "Некорректный идентификатор запроса"
        )

    return "ARIS-" + parsed.hex[:12].upper()