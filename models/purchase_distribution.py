from models.distribution import (
    EQUAL_FIRST,
    EQUAL_SPREAD,
    PROPORTIONAL,
    MANUAL,
    KEEP,
    distribute_amount,
    distribute_proportionally,
)


def get_purchase_distribution(
    connection,
    items,
    existing_instance_ids,
    total_purchase_price,
    total_shipping,
    price_method,
    shipping_method,
    row_order=None,
    purchase_id=None,
    preview=False,
    manual_prices=None,
    manual_shipping=None,
):
    new_products = [
        item["product_id"]
        for item in items
        for _ in range(item["count"])
    ]

    if row_order is None:
        row_order = [
            (product_id, None)
            for product_id in new_products
        ]

        row_order += [
            (None, instance_id)
            for instance_id in existing_instance_ids
        ]

    if (
        [p for p, i in row_order if i is None]
        != new_products
        or
        [i for p, i in row_order if i is not None]
        != list(existing_instance_ids)
    ):
        raise ValueError(
            "Нарушен порядок экземпляров закупки."
        )

    if not row_order:
        raise ValueError(
            "В закупке нет экземпляров."
        )

    weights = []
    old_prices = []
    old_shipping = []

    for product_id, instance_id in row_order:

        if instance_id is None:

            row = connection.execute(
                """
                SELECT manufacturer_price
                FROM products
                WHERE id = ?
                """,
                (product_id,)
            ).fetchone()

            if row is None:
                raise ValueError("Товар не найден.")

            weights.append(row[0])
            old_prices.append(None)
            old_shipping.append(None)

        else:

            row = connection.execute(
                """
                SELECT
                    p.manufacturer_price,
                    pi.allocated_purchase_price,
                    pi.allocated_shipping
                FROM instances i
                JOIN products p
                    ON p.id = i.product_id
                LEFT JOIN purchase_items pi
                    ON pi.instance_id = i.id
                    AND pi.purchase_id = ?
                WHERE i.id = ?
                """,
                (purchase_id, instance_id)
            ).fetchone()

            if row is None:
                raise ValueError(
                    "Экземпляр не найден."
                )

            weight, price, shipping = row

            weights.append(weight)
            old_prices.append(price)
            old_shipping.append(shipping)

    def allocate(
        total,
        method,
        saved,
        label,
        manual_values=None
    ):

        if method == KEEP:

            if preview:
                return saved

            if (
                any(v is None for v in saved)
                or sum(saved) != total
            ):
                raise ValueError(
                    f"{label}: прежнее распределение "
                    "не соответствует составу "
                    "или сумме закупки. "
                    "Выберите другой способ."
                )

            return saved

        if method == PROPORTIONAL:
            return distribute_proportionally(
                total,
                weights
            )

        if method in (EQUAL_FIRST, EQUAL_SPREAD):
            return distribute_amount(
                total,
                len(weights),
                method
            )

        if method == MANUAL:

            overrides = manual_values or {}

            if any(
                type(index) is not int
                or not 0 <= index < len(saved)
                for index in overrides
            ):
                raise ValueError(
                    "Нарушен порядок ручного распределения."
                )

            amounts = [
                overrides.get(index, value)
                for index, value in enumerate(saved)
            ]

            if any(
                value is not None and (
                    type(value) is not int
                    or not 0 <= value <= 100_000_000
                )
                for value in amounts
            ):
                raise ValueError(
                    f"{label}: некорректная сумма."
                )

            if not preview:

                if any(v is None for v in amounts):
                    raise ValueError(
                        f"{label}: заполните стоимость "
                        "всех экземпляров."
                    )

                if sum(amounts) != total:
                    raise ValueError(
                        f"{label}: распределённая сумма "
                        "не совпадает с общей суммой."
                    )

            return amounts

        raise ValueError(
            "Неизвестный способ распределения."
        )

    prices = allocate(
        total_purchase_price,
        price_method,
        old_prices,
        "Стоимость",
        manual_prices
    )

    shipping = allocate(
        total_shipping,
        shipping_method,
        old_shipping,
        "Доставка",
        manual_shipping
    )
    if preview:
        return list(zip(prices, shipping))
    new = []
    existing = []

    for (_, instance_id), price, ship in zip(
        row_order,
        prices,
        shipping
    ):
        if instance_id is None:
            new.append((price, ship))
        else:
            existing.append((price, ship))

    return new, existing