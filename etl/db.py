"""Database connection, configured from the .env file."""
import os

from dotenv import load_dotenv
from sqlalchemy import URL, create_engine


def get_engine():
    load_dotenv()
    password = os.getenv("DB_PASSWORD")
    if not password:
        raise SystemExit("DB_PASSWORD is empty. Copy .env.example to .env and fill it in.")
    url = URL.create(
        "mysql+pymysql",
        username=os.getenv("DB_USER", "etl_user"),
        password=password,
        host=os.getenv("DB_HOST", "127.0.0.1"),
        port=int(os.getenv("DB_PORT", "3306")),
        database=os.getenv("DB_NAME", "olist_etl"),
    )
    # pool_pre_ping replaces a dead connection before it is used
    return create_engine(url, pool_pre_ping=True)
