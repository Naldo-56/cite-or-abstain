import os
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo


def _admin(url: str, statement: str, name: str) -> None:
    with psycopg.connect(url, autocommit=True, connect_timeout=10) as connection:
        connection.execute(sql.SQL(statement).format(sql.Identifier(name)))


@pytest.fixture
def database_url():
    """A new empty database for one test, dropped afterwards.

    Only an unset variable skips: a server that cannot be reached is an error.
    """
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL is not set: this test needs PostgreSQL with pgvector")
    name = f"test_{uuid4().hex}"
    _admin(url, "CREATE DATABASE {}", name)
    yield make_conninfo(url, dbname=name)
    _admin(url, "DROP DATABASE {} WITH (FORCE)", name)


@pytest.fixture
def conn(database_url):
    with psycopg.connect(database_url) as connection:
        yield connection
