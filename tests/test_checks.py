"""Put one bad value into a real day and see whether the right check finds it."""
import json

import pandas as pd
import pytest
from sqlalchemy import text

from etl.extract import select_day
from helpers import load

DAY = "2017-11-24"
NO_SUCH_ID = "f" * 32


@pytest.fixture
def batch(source):
    return {table: df.reset_index(drop=True) for table, df in select_day(source, DAY).items()}


def rejected(conn, table):
    query = text(
        """SELECT reason, original_row FROM rejected_rows
           WHERE table_name = :t AND run_id = (SELECT MAX(run_id) FROM etl_runs)"""
    )
    return [(reason, json.loads(row)) for reason, row in conn.execute(query, {"t": table})]


BAD_VALUES = [
    ("orders", "order_id", None, "missing or invalid order id"),
    ("orders", "customer_id", None, "missing or invalid customer id"),
    ("orders", "customer_id", NO_SUCH_ID, "unknown customer"),
    ("orders", "order_status", "lost", "unknown status"),
    ("orders", "order_estimated_delivery_date", None, "missing or invalid date"),
    ("orders", "order_estimated_delivery_date", "2018-02-30 00:00:00", "missing or invalid date"),
    ("orders", "order_approved_at", "yesterday", "missing or invalid date"),
    ("orders", "order_delivered_customer_date", "2016-01-01 00:00:00", "delivered before purchased"),
    ("order_items", "order_id", None, "missing or invalid order id"),
    ("order_items", "order_item_id", "x", "missing or invalid item number"),
    ("order_items", "order_id", NO_SUCH_ID, "order missing or rejected"),
    ("order_items", "product_id", None, "missing or invalid product id"),
    ("order_items", "product_id", NO_SUCH_ID, "unknown product"),
    ("order_items", "seller_id", None, "missing or invalid seller id"),
    ("order_items", "shipping_limit_date", "2017-13-01 00:00:00", "missing or invalid date"),
    ("order_items", "price", "abc", "missing or invalid amount"),
    ("order_items", "price", None, "missing or invalid amount"),
    ("order_items", "price", "-10.00", "negative amount"),
    ("order_items", "freight_value", "-0.01", "negative amount"),
    ("order_payments", "order_id", NO_SUCH_ID, "order missing or rejected"),
    ("order_payments", "payment_sequential", None, "missing or invalid payment number"),
    ("order_payments", "payment_type", "cash", "unknown payment type"),
    ("order_payments", "payment_installments", "many", "missing or invalid installments"),
    ("order_payments", "payment_value", "12,50", "missing or invalid amount"),
    ("order_payments", "payment_value", "-5.00", "negative amount"),
]


@pytest.mark.parametrize("table, column, value, reason", BAD_VALUES)
def test_bad_value_is_rejected_with_the_right_reason(conn, batch, table, column, value, reason):
    batch[table].at[0, column] = value
    counts = load(conn, batch, DAY)
    found = rejected(conn, table)
    assert [r for r, _ in found] == [reason]
    assert found[0][1][column] == value  # the original value is kept
    assert counts[table]["loaded"] == counts[table]["read"] - 1


@pytest.mark.parametrize("table", ["orders", "order_items", "order_payments"])
def test_second_copy_of_a_row_is_rejected(conn, batch, table):
    batch[table] = pd.concat([batch[table], batch[table].head(1)], ignore_index=True)
    counts = load(conn, batch, DAY)
    assert [r for r, _ in rejected(conn, table)] == ["duplicate key"]
    assert counts[table]["loaded"] == counts[table]["read"] - 1


def test_items_and_payments_of_a_rejected_order_are_rejected_too(conn, batch):
    order_id = batch["orders"].at[0, "order_id"]
    batch["orders"].at[0, "order_status"] = "lost"
    load(conn, batch, DAY)
    for table in ("order_items", "order_payments"):
        expected = (batch[table]["order_id"] == order_id).sum()
        assert [r for r, _ in rejected(conn, table)] == ["order missing or rejected"] * expected


def test_order_from_another_day_is_not_loaded_twice(conn, source, batch):
    load(conn, batch, DAY)
    next_day = {t: df.reset_index(drop=True) for t, df in select_day(source, "2017-11-25").items()}
    next_day["orders"].at[0, "order_id"] = batch["orders"].at[0, "order_id"]
    load(conn, next_day, "2017-11-25")
    assert [r for r, _ in rejected(conn, "orders")] == ["order already loaded on another day"]
