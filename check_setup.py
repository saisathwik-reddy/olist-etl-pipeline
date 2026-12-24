"""Step 1 check: are the CSV files in place, and can Python reach MySQL?"""
from pathlib import Path

import pandas as pd
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from etl.db import get_engine

FILES = [
    "olist_orders_dataset.csv",
    "olist_order_items_dataset.csv",
    "olist_order_payments_dataset.csv",
    "olist_customers_dataset.csv",
    "olist_products_dataset.csv",
]


def check_files():
    ok = True
    for name in FILES:
        path = Path(__file__).parent / "data" / name
        if path.exists():
            print(f"OK       {name}: {len(pd.read_csv(path)):,} rows")
        else:
            print(f"MISSING  data/{name}")
            ok = False
    return ok


def check_database():
    try:
        with get_engine().connect() as conn:
            print("OK       MySQL version", conn.execute(text("SELECT VERSION()")).scalar())
        return True
    except SQLAlchemyError as err:
        print("FAILED   MySQL:", getattr(err, "orig", err))
        return False


if __name__ == "__main__":
    files_ok = check_files()
    db_ok = check_database()
    print("\nStep 1 done." if files_ok and db_ok else "\nNot ready yet.")
