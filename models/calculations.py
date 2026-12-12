def calculate_profit(
    sale_price,
    buyer_shipping,
    packaging,
    commission,
    purchase_price,
    purchase_shipping
):
    return (
        sale_price
        - buyer_shipping
        - packaging
        - commission
        - purchase_price
        - purchase_shipping
    )
def recalculate_instance_profit(connection, instance_id):
    rows = connection.execute(
        """
        SELECT
            si.id,
            si.sale_price,
            si.buyer_shipping,
            si.packaging,
            si.commission,
            i.purchase_price,
            i.purchase_shipping
        FROM sale_items si
        JOIN instances i ON i.id = si.instance_id
        WHERE si.instance_id = ?
        """,
        (instance_id,)
    ).fetchall()

    for sale_item_id, *amounts in rows:
        connection.execute(
            """
            UPDATE sale_items
            SET profit = ?
            WHERE id = ?
            """,
            (
                calculate_profit(*amounts),
                sale_item_id
            )
        )

def recalculate_sale_total(connection, sale_id):
    connection.execute(
        """
        UPDATE sales
        SET total_buyer_paid = (
            SELECT COALESCE(SUM(sale_price), 0)
            FROM sale_items
            WHERE sale_id = ?
        )
        WHERE id = ?
        """,
        (sale_id, sale_id)
    )