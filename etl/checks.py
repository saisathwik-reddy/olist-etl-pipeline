"""Quality checks on the staging tables.

Each check is a reason and a SQL condition that is true for a BAD row. A bad row
gets the first reason that matches. Bad rows go to rejected_rows, never to the
clean tables.
"""
from sqlalchemy import text

DATE_FORMAT = "^[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}$"


def bad_id(col):
    return f"{col} IS NULL OR {col} NOT REGEXP '^[0-9a-f]{{32}}$'"


def bad_int(col):
    return f"{col} IS NULL OR {col} NOT REGEXP '^[0-9]{{1,4}}$'"


def bad_date(col, required=False):
    # The second part finds dates that do not exist, such as 30 February
    wrong = f"({col} IS NOT NULL AND ({col} NOT REGEXP '{DATE_FORMAT}' OR CAST({col} AS DATETIME) IS NULL))"
    return f"{col} IS NULL OR {wrong}" if required else wrong


def bad_money(col):
    return f"{col} IS NULL OR {col} NOT REGEXP '^-?[0-9]{{1,8}}([.][0-9]{{1,2}})?$'"


def negative(col):
    return f"CAST({col} AS DECIMAL(10,2)) < 0"


NO_ORDER = "order_id NOT IN (SELECT order_id FROM stg_orders WHERE reject_reason IS NULL)"

CHECKS = {
    "orders": [
        ("missing or invalid order id", bad_id("order_id")),
        ("missing or invalid customer id", bad_id("customer_id")),
        ("unknown customer", "customer_id NOT IN (SELECT customer_id FROM customers)"),
        ("order already loaded on another day", "order_id IN (SELECT order_id FROM orders)"),
        (
            "unknown status",
            "order_status IS NULL OR order_status NOT IN ('created', 'approved', 'invoiced', "
            "'processing', 'shipped', 'delivered', 'canceled', 'unavailable')",
        ),
        (
            "missing or invalid date",
            " OR ".join(
                [
                    bad_date("order_purchase_timestamp", required=True),
                    bad_date("order_estimated_delivery_date", required=True),
                    bad_date("order_approved_at"),
                    bad_date("order_delivered_carrier_date"),
                    bad_date("order_delivered_customer_date"),
                ]
            ),
        ),
        ("delivered before purchased", "order_delivered_customer_date < order_purchase_timestamp"),
    ],
    "order_items": [
        ("missing or invalid order id", bad_id("order_id")),
        ("missing or invalid item number", bad_int("order_item_id")),
        ("order missing or rejected", NO_ORDER),
        ("missing or invalid product id", bad_id("product_id")),
        ("unknown product", "product_id NOT IN (SELECT product_id FROM products)"),
        ("missing or invalid seller id", bad_id("seller_id")),
        ("missing or invalid date", bad_date("shipping_limit_date", required=True)),
        ("missing or invalid amount", f"{bad_money('price')} OR {bad_money('freight_value')}"),
        ("negative amount", f"{negative('price')} OR {negative('freight_value')}"),
    ],
    "order_payments": [
        ("missing or invalid order id", bad_id("order_id")),
        ("missing or invalid payment number", bad_int("payment_sequential")),
        ("order missing or rejected", NO_ORDER),
        (
            "unknown payment type",
            "payment_type IS NULL OR payment_type NOT IN "
            "('credit_card', 'boleto', 'voucher', 'debit_card', 'not_defined')",
        ),
        ("missing or invalid installments", bad_int("payment_installments")),
        ("missing or invalid amount", bad_money("payment_value")),
        ("negative amount", negative("payment_value")),
    ],
}

KEYS = {
    "orders": ["order_id"],
    "order_items": ["order_id", "order_item_id"],
    "order_payments": ["order_id", "payment_sequential"],
}


def mark(conn, table, reason, select_ids):
    ids = [row[0] for row in conn.execute(text(select_ids))]
    if ids:
        conn.execute(
            text(f"UPDATE stg_{table} SET reject_reason = :reason WHERE stg_id = :id"),
            [{"reason": reason, "id": i} for i in ids],
        )


def run_checks(conn):
    """Write a reject_reason next to every bad staging row.

    Orders are checked first, because items and payments depend on them.
    """
    for table, checks in CHECKS.items():
        for reason, condition in checks:
            mark(
                conn, table, reason,
                f"SELECT stg_id FROM stg_{table} WHERE reject_reason IS NULL AND ({condition})",
            )
        # Duplicates last: keep the first good row, reject the others
        mark(
            conn, table, "duplicate key",
            f"""SELECT stg_id FROM (
                    SELECT stg_id, ROW_NUMBER() OVER (
                        PARTITION BY {', '.join(KEYS[table])} ORDER BY stg_id) AS copy_number
                    FROM stg_{table} WHERE reject_reason IS NULL
                ) AS numbered WHERE copy_number > 1""",
        )


def save_rejected(conn, table, columns, run_id):
    """Copy the bad rows to rejected_rows, with the original values as JSON."""
    row_key = ", ".join(KEYS[table])
    as_json = ", ".join(f"'{c}', {c}" for c in columns)
    result = conn.execute(
        text(
            f"""INSERT INTO rejected_rows (run_id, table_name, row_key, reason, original_row)
                SELECT :run_id, '{table}', LEFT(CONCAT_WS('/', {row_key}), 255), reject_reason,
                       JSON_OBJECT({as_json})
                FROM stg_{table} WHERE reject_reason IS NOT NULL"""
        ),
        {"run_id": run_id},
    )
    return result.rowcount
