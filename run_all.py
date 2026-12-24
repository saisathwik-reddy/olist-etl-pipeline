"""Load every day, then the rows that belong to no day.

  python run_all.py            load everything
  python run_all.py --resume   skip days that are already loaded
"""
import logging
import sys
import time
from pathlib import Path

from sqlalchemy import text

from etl.db import get_engine
from etl.extract import list_days, read_source, select_day, select_leftovers
from etl.runs import close_interrupted_runs, is_temporary, run_batch

log = logging.getLogger("etl")


def set_up_logging():
    folder = Path(__file__).parent / "logs"
    folder.mkdir(exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[logging.StreamHandler(), logging.FileHandler(folder / "etl.log")],
    )


def loaded_days(engine):
    """Days whose latest run was successful."""
    query = """SELECT DATE_FORMAT(batch_date, '%Y-%m-%d') FROM etl_runs
               WHERE status = 'success' AND run_id IN (SELECT MAX(run_id) FROM etl_runs GROUP BY batch_date)"""
    with engine.connect() as conn:
        return {row[0] for row in conn.execute(text(query))}


def main():
    set_up_logging()
    engine = get_engine()
    source = read_source()
    interrupted = close_interrupted_runs(engine)
    if interrupted:
        log.warning("%d interrupted run(s) marked as failed", interrupted)

    days = list_days(source)
    if "--resume" in sys.argv:
        done = loaded_days(engine)
        days = [d for d in days if d not in done]
    log.info("%d days to load", len(days))

    start = time.time()
    totals = {"read": 0, "loaded": 0, "rejected": 0}
    failed = []
    for number, day in enumerate(days + [None], start=1):
        batch = select_leftovers(source) if day is None else select_day(source, day)
        try:
            counts = run_batch(engine, batch, day)
        except Exception as error:
            failed.append(day or "rows without a day")
            if is_temporary(error):
                log.error("Database unavailable, stopping. Continue later with --resume")
                break
            continue  # a problem in one day must not stop the others
        for table_counts in counts.values():
            for key in totals:
                totals[key] += table_counts[key]
        if number % 100 == 0:
            log.info("%d batches done", number)

    log.info(
        "Finished in %.0f s: read %s, loaded %s, rejected %s, failed batches %d",
        time.time() - start, f"{totals['read']:,}", f"{totals['loaded']:,}", f"{totals['rejected']:,}", len(failed),
    )
    if failed:
        raise SystemExit(f"Failed: {', '.join(failed)}")


if __name__ == "__main__":
    main()
