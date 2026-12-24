"""Read the Olist CSV files and pick out one day."""
from pathlib import Path

import pandas as pd

DATA_DIR = Path(__file__).parent.parent / "data"


def read_csv(name):
    # Read everything as text. The clean tables decide the types later.
    df = pd.read_csv(DATA_DIR / f"olist_{name}_dataset.csv", dtype=str)
    # pandas marks empty cells as NaN, but MySQL needs None (NULL)
    return df.astype(object).where(df.notna(), None)


def read_source():
    return {name: read_csv(name) for name in ("orders", "order_items", "order_payments")}


def select_day(source, day):
    """Return the orders of one day, plus the items and payments of those orders.

    Items and payments have no purchase date, so they are found through order_id.
    """
    orders = source["orders"]
    # The timestamp looks like "2017-11-24 10:56:33", so the date is the start of it
    orders = orders[orders["order_purchase_timestamp"].str.startswith(day, na=False)]
    ids = orders["order_id"]
    items = source["order_items"]
    payments = source["order_payments"]
    return {
        "orders": orders,
        "order_items": items[items["order_id"].isin(ids)],
        "order_payments": payments[payments["order_id"].isin(ids)],
    }


def order_days(source):
    """The purchase date of every order, or None if it is missing or not a real date."""
    dates = pd.to_datetime(
        source["orders"]["order_purchase_timestamp"].str[:10], format="%Y-%m-%d", errors="coerce"
    )
    return dates.dt.strftime("%Y-%m-%d").astype(object).where(dates.notna(), None)


def list_days(source):
    return sorted(order_days(source).dropna().unique())


def select_leftovers(source):
    """Rows that belong to no day: orders without a real date, and items or
    payments whose order is not in the file or has no real date."""
    has_day = order_days(source).notna()
    ids = source["orders"].loc[has_day, "order_id"]
    items = source["order_items"]
    payments = source["order_payments"]
    return {
        "orders": source["orders"][~has_day],
        "order_items": items[~items["order_id"].isin(ids)],
        "order_payments": payments[~payments["order_id"].isin(ids)],
    }
