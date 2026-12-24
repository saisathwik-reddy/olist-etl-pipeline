"""These tests use the real database, but every change is rolled back."""
import pytest
from sqlalchemy import text

from etl.extract import select_day
from etl.load import TABLES, copy_to_clean
from helpers import load

DAY = "2017-11-24"
NEXT_DAY = "2017-11-25"


def count_rows(conn):
    return {t: conn.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar() for t in TABLES}


def test_every_row_of_the_day_is_loaded(conn, source):
    batch = select_day(source, DAY)
    loaded = load(conn, batch, DAY)
    for table in TABLES:
        assert loaded[table] == {"read": len(batch[table]), "loaded": len(batch[table]), "rejected": 0}
    assert loaded["orders"]["loaded"] == 1176  # Black Friday 2017


def test_running_twice_changes_nothing(conn, source):
    batch = select_day(source, DAY)
    load(conn, batch, DAY)
    first = count_rows(conn)
    load(conn, batch, DAY)
    assert count_rows(conn) == first


def test_reloading_a_day_keeps_other_days(conn, source):
    load(conn, select_day(source, NEXT_DAY), NEXT_DAY)
    for _ in range(2):
        load(conn, select_day(source, DAY), DAY)
    left = conn.execute(
        text("SELECT COUNT(*) FROM orders WHERE DATE(order_purchase_timestamp) = :d"), {"d": NEXT_DAY}
    ).scalar()
    assert left == len(select_day(source, NEXT_DAY)["orders"])


def test_a_failure_halfway_undoes_the_whole_day(conn, source, monkeypatch):
    good = select_day(source, DAY)
    load(conn, good, DAY)
    before = count_rows(conn)

    # Payments load last, so orders and items are already in when this fails
    def broken_copy(conn, table, columns):
        if table == "order_payments":
            raise ConnectionError("lost connection")
        return copy_to_clean(conn, table, columns)

    monkeypatch.setattr("etl.load.copy_to_clean", broken_copy)
    with pytest.raises(ConnectionError):
        with conn.begin_nested():
            load(conn, good, DAY)
    assert count_rows(conn) == before
