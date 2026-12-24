"""Create all tables from sql/01_tables.sql.

  python create_tables.py           create them in an empty database
  python create_tables.py --reset   delete every table in olist_etl first
"""
import sys
from pathlib import Path

from sqlalchemy import MetaData, inspect, text
from sqlalchemy.exc import SQLAlchemyError

from etl.db import get_engine

SQL_FILE = Path(__file__).parent / "sql" / "01_tables.sql"


def read_statements():
    # Drop comments first, because a comment may contain a semicolon
    lines = [line.split("--")[0] for line in SQL_FILE.read_text().splitlines()]
    return [s.strip() for s in "\n".join(lines).split(";") if s.strip()]


def main():
    engine = get_engine()
    if "--reset" in sys.argv:
        old = MetaData()
        old.reflect(engine)
        old.drop_all(engine)
        print(f"Deleted {len(old.tables)} tables")

    with engine.begin() as conn:
        for statement in read_statements():
            try:
                conn.execute(text(statement))
            except SQLAlchemyError as err:
                raise SystemExit(f"FAILED: {statement.splitlines()[0]}\n{err.orig}")

    for name in sorted(inspect(engine).get_table_names()):
        key = inspect(engine).get_pk_constraint(name)["constrained_columns"]
        print(f"OK  {name}  key: {', '.join(key) or 'none'}")


if __name__ == "__main__":
    main()
