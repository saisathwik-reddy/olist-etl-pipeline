"""Run one batch: record it in etl_runs, and retry if the database is unavailable."""
import logging
import time

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from etl.load import load_day

log = logging.getLogger("etl")

WAIT_SECONDS = [5, 10, 20]  # so at most 4 attempts

# MySQL error codes that can go away by themselves
TEMPORARY = {
    1040,  # too many connections
    1053,  # server is shutting down
    1205,  # waited too long for a lock
    1213,  # deadlock
    2003,  # cannot connect
    2006,  # connection is gone
    2013,  # connection lost during a query
}


def is_temporary(error):
    """Bad data or a bug fails the same way every time, so only retry these."""
    if not isinstance(error, DBAPIError):
        return False
    code = error.orig.args[0] if error.orig is not None and error.orig.args else None
    return error.connection_invalidated or code in TEMPORARY


def start_run(conn, day):
    return conn.execute(text("INSERT INTO etl_runs (batch_date) VALUES (:day)"), {"day": day}).lastrowid


def finish_run(conn, run_id, attempt, counts):
    totals = {key: sum(c[key] for c in counts.values()) for key in ("read", "loaded", "rejected")}
    conn.execute(
        text(
            """UPDATE etl_runs SET status = 'success', ended_at = CURRENT_TIMESTAMP(3), attempts = :attempt,
                      rows_read = :read, rows_loaded = :loaded, rows_rejected = :rejected
               WHERE run_id = :run_id"""
        ),
        {**totals, "attempt": attempt, "run_id": run_id},
    )


def fail_run(conn, run_id, attempt, error):
    conn.execute(
        text(
            """UPDATE etl_runs SET status = 'failed', ended_at = CURRENT_TIMESTAMP(3),
                      attempts = :attempt, error_message = :message
               WHERE run_id = :run_id"""
        ),
        {"attempt": attempt, "message": str(error)[:2000], "run_id": run_id},
    )


def close_interrupted_runs(engine):
    """A run still marked 'running' was cut off, for example because the computer
    was turned off. This assumes only one pipeline runs at a time."""
    with engine.begin() as conn:
        return conn.execute(
            text(
                """UPDATE etl_runs SET status = 'failed', ended_at = CURRENT_TIMESTAMP(3),
                          error_message = 'interrupted' WHERE status = 'running'"""
            )
        ).rowcount


def run_batch(engine, batch, day):
    """Load one batch. Returns the counts, or raises the last error."""
    name = day or "rows without a day"
    run_id = None
    for attempt in range(1, len(WAIT_SECONDS) + 2):
        try:
            if run_id is None:
                # Its own transaction, so the record stays even if the load is undone
                with engine.begin() as conn:
                    run_id = start_run(conn, day)
            with engine.begin() as conn:
                counts = load_day(conn, batch, day, run_id)
                finish_run(conn, run_id, attempt, counts)
            return counts
        except Exception as error:
            if is_temporary(error) and attempt <= len(WAIT_SECONDS):
                wait = WAIT_SECONDS[attempt - 1]
                log.warning("%s: attempt %d failed, next try in %d s (%s)", name, attempt, wait, error.orig)
                time.sleep(wait)
                continue
            log.error("%s: failed after %d attempt(s): %s", name, attempt, str(error).splitlines()[0])
            if run_id is not None:
                try:
                    with engine.begin() as conn:
                        fail_run(conn, run_id, attempt, error)
                except DBAPIError:
                    log.error("%s: could not record the failure, database unavailable", name)
            raise
