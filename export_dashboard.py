"""Export the runs in the database for the dashboard."""
from etl.db import get_engine
from etl.export import export

if __name__ == "__main__":
    with get_engine().connect() as conn:
        export(conn, "original data")
