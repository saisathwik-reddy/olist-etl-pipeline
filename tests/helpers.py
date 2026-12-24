from etl.load import load_day
from etl.runs import start_run


def load(conn, batch, day):
    return load_day(conn, batch, day, start_run(conn, day))
