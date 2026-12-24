"""Load one day of orders:  python run_day.py 2017-11-24"""
import logging
import sys
from datetime import date

from etl.db import get_engine
from etl.extract import read_source, select_day
from etl.runs import run_batch


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    try:
        day = date.fromisoformat(sys.argv[1]).isoformat()
    except ValueError:
        raise SystemExit("Write the date like this: 2017-11-24")
    counts = run_batch(get_engine(), select_day(read_source(), day), day)
    for table, c in counts.items():
        print(f"{table:15} read {c['read']:>6,}   loaded {c['loaded']:>6,}   rejected {c['rejected']:>5,}")


if __name__ == "__main__":
    main()
