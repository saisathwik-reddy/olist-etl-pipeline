"""Retries and the run log. These runs are committed, so they use a day that
does not exist in the data and are deleted afterwards."""
import pandas as pd
import pymysql
import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

import etl.runs
from etl.db import get_engine
from etl.extract import list_days, select_day, select_leftovers
from etl.runs import run_batch

TEST_DAY = "1999-01-01"
COUNTS = {"orders": {"read": 3, "loaded": 2, "rejected": 1}}


@pytest.fixture
def engine():
    engine = get_engine()
    yield engine
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM etl_runs WHERE batch_date = :d"), {"d": TEST_DAY})


@pytest.fixture
def waits(monkeypatch):
    """Record the waiting times instead of really waiting."""
    seen = []
    monkeypatch.setattr(etl.runs.time, "sleep", seen.append)
    return seen


def fail_times(monkeypatch, number, error):
    """Make load_day fail a number of times, then work."""
    calls = []

    def fake_load_day(conn, batch, day, run_id):
        calls.append(1)
        if len(calls) <= number:
            raise error
        return COUNTS

    monkeypatch.setattr(etl.runs, "load_day", fake_load_day)
    return calls


def last_run(engine):
    query = "SELECT * FROM etl_runs WHERE batch_date = :d"
    with engine.connect() as conn:
        rows = conn.execute(text(query), {"d": TEST_DAY}).mappings().all()
    assert len(rows) == 1
    return rows[0]


LOST = OperationalError("INSERT", {}, pymysql.err.OperationalError(2013, "Lost connection"))
BAD_DATA = OperationalError("INSERT", {}, pymysql.err.OperationalError(1366, "Incorrect value"))


def test_lost_connection_is_retried(engine, monkeypatch, waits):
    fail_times(monkeypatch, 2, LOST)
    assert run_batch(engine, {}, TEST_DAY) == COUNTS
    run = last_run(engine)
    assert (run["status"], run["attempts"], run["rows_rejected"]) == ("success", 3, 1)
    assert waits == [5, 10]


def test_it_gives_up_after_four_attempts(engine, monkeypatch, waits):
    calls = fail_times(monkeypatch, 99, LOST)
    with pytest.raises(OperationalError):
        run_batch(engine, {}, TEST_DAY)
    run = last_run(engine)
    assert (run["status"], run["attempts"], len(calls)) == ("failed", 4, 4)
    assert "Lost connection" in run["error_message"]


@pytest.mark.parametrize("error", [BAD_DATA, ValueError("a bug")])
def test_other_errors_are_not_retried(engine, monkeypatch, waits, error):
    calls = fail_times(monkeypatch, 99, error)
    with pytest.raises(type(error)):
        run_batch(engine, {}, TEST_DAY)
    assert (last_run(engine)["status"], len(calls), waits) == ("failed", 1, [])


def test_days_and_leftovers_cover_every_row_once(source):
    broken = {table: df.copy() for table, df in source.items()}
    orders = broken["orders"]
    orders.at[0, "order_purchase_timestamp"] = None
    orders.at[1, "order_purchase_timestamp"] = "2018-02-30 10:00:00"
    broken["order_payments"].at[0, "order_id"] = "f" * 32

    leftovers = select_leftovers(broken)
    assert len(leftovers["orders"]) == 2
    assert "f" * 32 in set(leftovers["order_payments"]["order_id"])

    days = list_days(broken)
    assert len(days) == 634
    for table in broken:
        # Three days and the leftovers must not share any row
        parts = [select_day(broken, d)[table] for d in days[300:303]] + [leftovers[table]]
        index = pd.concat(parts).index
        assert index.is_unique
    in_days = orders["order_purchase_timestamp"].str[:10].isin(days).sum()
    assert in_days + len(leftovers["orders"]) == len(orders)
