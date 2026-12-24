"""One-time setup: create the database and etl_user, and save its password in .env.

Asks for the MySQL root password (hidden, never stored). The etl_user password
is random. Safe to run again: it only sets a new etl_user password.
"""
import secrets
from getpass import getpass
from pathlib import Path

import pymysql

ENV_FILE = Path(__file__).parent / ".env"


def main():
    root_password = getpass("MySQL root password (from the installer): ")
    try:
        conn = pymysql.connect(host="127.0.0.1", user="root", password=root_password)
    except pymysql.err.OperationalError as err:
        raise SystemExit(f"Could not log in: {err.args[1]}")

    # letters + digits + symbols, in case MySQL enforces a password policy
    password = secrets.token_urlsafe(18) + "aA1-"
    with conn, conn.cursor() as cur:
        cur.execute("CREATE DATABASE IF NOT EXISTS olist_etl CHARACTER SET utf8mb4")
        cur.execute("CREATE USER IF NOT EXISTS 'etl_user'@'localhost' IDENTIFIED BY %s", (password,))
        cur.execute("ALTER USER 'etl_user'@'localhost' IDENTIFIED BY %s", (password,))
        cur.execute("GRANT ALL PRIVILEGES ON olist_etl.* TO 'etl_user'@'localhost'")

    ENV_FILE.write_text(
        "DB_HOST=127.0.0.1\nDB_PORT=3306\nDB_NAME=olist_etl\n"
        f"DB_USER=etl_user\nDB_PASSWORD={password}\n"
    )
    ENV_FILE.chmod(0o600)
    print("Done: database olist_etl and user etl_user created, password saved in .env")


if __name__ == "__main__":
    main()
