"""Shared test setup. Tests use the real database, but every change is rolled back."""
import pytest

from etl.db import get_engine
from etl.extract import read_source


@pytest.fixture(scope="module")
def source():
    return read_source()


@pytest.fixture
def conn():
    with get_engine().connect() as connection:
        transaction = connection.begin()
        yield connection
        transaction.rollback()
