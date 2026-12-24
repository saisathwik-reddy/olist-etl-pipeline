"""Load customers and products once, before the first daily batch."""
from sqlalchemy import text

from etl.db import get_engine
from etl.extract import read_csv


def main():
    customers = read_csv("customers")
    products = read_csv("products")[["product_id", "product_category_name"]]
    with get_engine().begin() as conn:
        for name, df in (("customers", customers), ("products", products)):
            if conn.execute(text(f"SELECT COUNT(*) FROM {name}")).scalar():
                print(f"{name}: already loaded, skipped")
                continue
            df.to_sql(name, conn, if_exists="append", index=False, chunksize=5000)
            print(f"{name}: {len(df):,} rows loaded")


if __name__ == "__main__":
    main()
