EQUAL_FIRST = "equal_first"
EQUAL_SPREAD = "equal_spread"
PROPORTIONAL = "proportional"
MANUAL = "manual"
KEEP = "keep"


def _validate_total(total_amount):
    if type(total_amount) is not int or total_amount < 0:
        raise ValueError(
            "Сумма должна быть целым неотрицательным числом."
        )


def distribute_amount(
    total_amount,
    count,
    method=EQUAL_FIRST
):
    _validate_total(total_amount)

    if type(count) is not int or count <= 0:
        raise ValueError(
            "Количество экземпляров должно быть больше нуля."
        )

    base, remainder = divmod(total_amount, count)

    amounts = [base] * count

    if method == EQUAL_FIRST:
        amounts[0] += remainder

    elif method == EQUAL_SPREAD:
        for index in range(remainder):
            amounts[index] += 1

    else:
        raise ValueError(
            "Неизвестный способ равномерного распределения."
        )

    return amounts


def distribute_proportionally(
    total_amount,
    manufacturer_prices
):
    _validate_total(total_amount)

    prices = list(manufacturer_prices)
    count = len(prices)

    if count == 0:
        raise ValueError("В закупке нет экземпляров.")

    for price in prices:
        if price is not None and (
            type(price) is not int or price < 0
        ):
            raise ValueError(
                "Некорректная цена производителя."
            )

    known = [
        i for i, price in enumerate(prices)
        if price
    ]

    missing = [
        i for i, price in enumerate(prices)
        if not price
    ]

    # Если цены отсутствуют у всех экземпляров,
    # распределяем сумму поровну.
    if not known:
        return distribute_amount(
            total_amount,
            count,
            EQUAL_SPREAD
        )

    amounts = [0] * count

    # Выделяем равную долю экземплярам без цены.
    equal_share = total_amount // count

    for index in missing:
        amounts[index] = equal_share

    remaining = (
        total_amount
        - equal_share * len(missing)
    )

    total_weight = sum(
        prices[i] for i in known
    )

    remainders = []

    # Распределяем оставшуюся сумму пропорционально.
    for index in known:
        amount, remainder = divmod(
            remaining * prices[index],
            total_weight
        )

        amounts[index] = amount

        remainders.append(
            (index, remainder)
        )

    # Распределяем остаток от округления.
    rest = total_amount - sum(amounts)

    remainders.sort(
        key=lambda item: (-item[1], item[0])
    )

    for index, _ in remainders[:rest]:
        amounts[index] += 1

    return amounts