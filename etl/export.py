"""Save the run log and the rejected rows as CSV files for the Tableau dashboard."""
from pathlib import Path

import pandas as pd
from sqlalchemy import text

FOLDER = Path(__file__).parent.parent / "dashboard"

QUERIES = {
    "runs": """SELECT batch_date, status, attempts, rows_read, rows_loaded, rows_rejected,
                      TIMESTAMPDIFF(MICROSECOND, started_at, ended_at) / 1000000 AS seconds
               FROM etl_runs WHERE run_id >= :first_run ORDER BY run_id""",
    "rejected": """SELECT r.batch_date, x.table_name, x.reason, COUNT(*) AS rejected_rows
                   FROM rejected_rows x JOIN etl_runs r ON r.run_id = x.run_id
                   WHERE x.run_id >= :first_run
                   GROUP BY r.batch_date, x.table_name, x.reason ORDER BY 1, 2, 3""",
}


def export(conn, data_set, first_run=1):
    """Each file holds several data sets, so replace only the rows of this one."""
    FOLDER.mkdir(exist_ok=True)
    for name, query in QUERIES.items():
        rows = conn.execute(text(query), {"first_run": first_run})
        new = pd.DataFrame(rows.fetchall(), columns=list(rows.keys()))
        new.insert(0, "data_set", data_set)
        path = FOLDER / f"{name}.csv"
        if path.exists():
            old = pd.read_csv(path, dtype=str)
            new = pd.concat([old[old["data_set"] != data_set], new], ignore_index=True)
        new.to_csv(path, index=False)
        print(f"Saved {path.relative_to(FOLDER.parent)}")
