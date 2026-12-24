"""Load one day: CSV rows -> staging tables -> checks -> clean tables."""
from sqlalchemy import text

from etl.checks import run_checks, save_rejected

# Parents first: an item or payment needs its order to exist
TABLES = ["orders", "order_items", "order_payments"]


def fill_staging(conn, batch):
    for table in TABLES:
        # DELETE, not TRUNCATE: in MySQL, TRUNCATE commits at once and
        # would break the transaction
        conn.execute(text(f"DELETE FROM stg_{table}"))
        batch[table].to_sql(f"stg_{table}", conn, if_exists="append", index=False, chunksize=1000)


def delete_day(conn, day):
    """Remove what an earlier run loaded for this day (children first)."""
    in_day = "order_purchase_timestamp >= :day AND order_purchase_timestamp < :day + INTERVAL 1 DAY"
    for table in ("order_items", "order_payments"):
        conn.execute(
            text(f"DELETE FROM {table} WHERE order_id IN (SELECT order_id FROM orders WHERE {in_day})"),
            {"day": day},
        )
    conn.execute(text(f"DELETE FROM orders WHERE {in_day}"), {"day": day})


def copy_to_clean(conn, table, columns):
    names = ", ".join(columns)
    result = conn.execute(
        text(f"INSERT INTO {table} ({names}) SELECT {names} FROM stg_{table} WHERE reject_reason IS NULL")
    )
    return result.rowcount


def load_day(conn, batch, day, run_id):
    """Check one day and replace it in the clean tables. The caller owns the transaction.

    day is None for the final batch of rows that belong to no day.
    """
    fill_staging(conn, batch)
    if day is not None:
        delete_day(conn, day)
    run_checks(conn)

    counts = {}
    for table in TABLES:
        columns = list(batch[table].columns)
        read = len(batch[table])
        rejected = save_rejected(conn, table, columns, run_id)
        loaded = copy_to_clean(conn, table, columns)
        # Reconciliation: no row may disappear without a reason
        if read != loaded + rejected:
            raise RuntimeError(f"{table}: read {read}, but loaded {loaded} + rejected {rejected}")
        counts[table] = {"read": read, "loaded": loaded, "rejected": rejected}
    return counts
