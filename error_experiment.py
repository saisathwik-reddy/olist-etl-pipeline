"""Plant known errors in a copy of the data and measure what the pipeline finds.

  python error_experiment.py          uses seed 1
  python error_experiment.py 2        uses another random choice of rows

The CSV files are never changed, and everything in the database is rolled back.
"""
import csv
import json
import random
import sys
from collections import Counter
from pathlib import Path

import pandas as pd
from sqlalchemy import text

from etl.db import get_engine
from etl.export import export
from etl.extract import list_days, read_source, select_day, select_leftovers
from etl.load import TABLES, load_day
from etl.runs import finish_run, start_run

PER_TYPE = 100


def shift(timestamp, days):
    return (pd.Timestamp(timestamp) + pd.Timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")


# Each function gets one row (a dict) and returns the broken version.

def missing_price(row, rng, ids):
    return {**row, "price": None}

def negative_payment(row, rng, ids):
    return {**row, "payment_value": "-" + row["payment_value"]}

def decimal_comma(row, rng, ids):
    return {**row, "price": f"{float(row['price']):.2f}".replace(".", ",")}

def delivered_too_early(row, rng, ids):
    return {**row, "order_delivered_customer_date": shift(row["order_purchase_timestamp"], -rng.randint(1, 30))}

def payment_without_order(row, rng, ids):
    return {**row, "order_id": f"{rng.getrandbits(128):032x}"}

def same_row_twice(row, rng, ids):
    return dict(row)  # added as an extra row

def price_100_times_too_high(row, rng, ids):
    return {**row, "price": f"{float(row['price']) * 100:.2f}"}

def payment_digits_swapped(row, rng, ids):
    """12.34 becomes 21.34: swap the first two neighbouring digits that differ."""
    value = row["payment_value"]
    for i in range(len(value) - 1):
        a, b = value[i], value[i + 1]
        if a.isdigit() and b.isdigit() and a != b:
            return {**row, "payment_value": value[:i] + b + a + value[i + 2:]}
    return None

def delivery_one_month_late(row, rng, ids):
    return {**row, "order_delivered_customer_date": shift(row["order_delivered_customer_date"], 30)}

def wrong_product(row, rng, ids):
    return {**row, "product_id": rng.choice(ids)}


# (error, table, visible in the row itself?)
ERRORS = [
    (missing_price, "order_items", True),
    (negative_payment, "order_payments", True),
    (decimal_comma, "order_items", True),
    (delivered_too_early, "orders", True),
    (payment_without_order, "order_payments", True),
    (same_row_twice, "order_items", True),
    (price_100_times_too_high, "order_items", False),
    (payment_digits_swapped, "order_payments", False),
    (delivery_one_month_late, "orders", False),
    (wrong_product, "order_items", False),
]


def as_key(row, columns):
    return tuple(row[c] for c in columns)


def plant(source, rng):
    """Return a broken copy of the data and a list of what was broken."""
    broken = {table: df.copy() for table, df in source.items()}
    records = {table: df.to_dict("records") for table, df in source.items()}
    product_ids = list(source["order_items"]["product_id"].unique())
    used_orders = set()  # one error per order, so errors cannot hide each other
    planted = []
    for function, table, visible in ERRORS:
        positions = list(range(len(records[table])))
        rng.shuffle(positions)
        changed, extra, count = {}, [], 0
        for position in positions:
            row = records[table][position]
            if row["order_id"] in used_orders:
                continue
            if table == "orders" and row["order_delivered_customer_date"] is None:
                continue
            new = function(row, rng, product_ids)
            if new is None or (new == row and function is not same_row_twice):
                continue
            used_orders.add(row["order_id"])
            planted.append({"type": function.__name__, "table": table, "visible": visible,
                            "row": new, "original_order": row["order_id"]})
            if function is same_row_twice:
                extra.append(new)
            else:
                changed[position] = new
            count += 1
            if count == PER_TYPE:
                break
        for position, new in changed.items():
            for column, value in new.items():
                broken[table].iat[position, broken[table].columns.get_loc(column)] = value
        if extra:
            broken[table] = pd.concat([broken[table], pd.DataFrame(extra, dtype=object)], ignore_index=True)
    return broken, planted


def run_pipeline(conn, source):
    """Load everything inside the open transaction and return what was found."""
    for table in reversed(TABLES):
        conn.execute(text(f"DELETE FROM {table}"))
    first_run = None
    totals = Counter()
    for day in list_days(source) + [None]:
        batch = select_leftovers(source) if day is None else select_day(source, day)
        run_id = start_run(conn, day)
        first_run = first_run or run_id
        counts = load_day(conn, batch, day, run_id)
        finish_run(conn, run_id, 1, counts)
        for table_counts in counts.values():
            totals.update(table_counts)
    rejected = conn.execute(
        text("SELECT table_name, reason, original_row FROM rejected_rows WHERE run_id >= :r"), {"r": first_run}
    ).fetchall()
    suspicious = {row[0] for row in conn.execute(text("SELECT order_id FROM suspicious_orders"))}
    export(conn, "with planted errors", first_run)
    return totals, rejected, suspicious


def main():
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    source = read_source()
    broken, planted = plant(source, random.Random(seed))
    with get_engine().connect() as conn:
        transaction = conn.begin()
        already_suspicious = {r[0] for r in conn.execute(text("SELECT order_id FROM suspicious_orders"))}
        totals, rejected, suspicious = run_pipeline(conn, broken)
        transaction.rollback()

    # Match rejected rows to planted errors by comparing all their values
    found = Counter()
    for table, reason, original in rejected:
        found[(table, as_key(json.loads(original), source[table].columns))] += 1
    results = {f.__name__: {"visible": v, "planted": 0, "rejected": 0, "warned": 0} for f, _, v in ERRORS}
    for error in planted:
        result = results[error["type"]]
        result["planted"] += 1
        key = (error["table"], as_key(error["row"], source[error["table"]].columns))
        if found[key] > 0:
            found[key] -= 1
            result["rejected"] += 1
        elif error["original_order"] in suspicious - already_suspicious:
            result["warned"] += 1

    # The rest: items and payments of a rejected order, or good rows rejected by mistake
    order_errors = {e["original_order"] for e in planted if e["table"] == "orders"}
    follow_on = false_alarms = 0
    for (table, key), number in found.items():
        order_id = key[list(source[table].columns).index("order_id")]
        if table != "orders" and order_id in order_errors:
            follow_on += number
        else:
            false_alarms += number

    print(f"Seed {seed}: read {totals['read']:,}, loaded {totals['loaded']:,}, rejected {totals['rejected']:,}\n")
    print(f"{'error':28}{'planted':>8}{'rejected':>10}{'warned':>8}{'missed':>8}")
    folder = Path(__file__).parent / "results"
    folder.mkdir(exist_ok=True)
    with open(folder / f"error_test_seed{seed}.csv", "w", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["error", "visible_in_row", "planted", "rejected", "warned", "missed"])
        for name, r in results.items():
            missed = r["planted"] - r["rejected"] - r["warned"]
            print(f"{name:28}{r['planted']:>8}{r['rejected']:>10}{r['warned']:>8}{missed:>8}")
            writer.writerow([name, r["visible"], r["planted"], r["rejected"], r["warned"], missed])
    print(f"\nRows rejected because their order was rejected: {follow_on}")
    print(f"Good rows rejected by mistake: {false_alarms}")
    print(f"Orders already suspicious in the original data: {len(already_suspicious)}")


if __name__ == "__main__":
    main()
