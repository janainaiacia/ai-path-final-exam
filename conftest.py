"""A throwaway database in the local Postgres, for the tests that need one.

Each test gets its own schema with the same tables as the real database, from the
Flyway files. The whole test database is deleted after the run. The tests are skipped
when Postgres is not running.
"""

import os
import re
import uuid
from pathlib import Path

import psycopg
import pytest
from psycopg.conninfo import make_conninfo

ROOT = Path(__file__).resolve().parent


def _database_url() -> str | None:
    if os.environ.get("TEST_DATABASE_URL"):
        return os.environ["TEST_DATABASE_URL"]
    env_file = ROOT / ".env"
    if not env_file.exists():
        return None
    env = dict(
        line.split("=", 1) for line in env_file.read_text().splitlines() if "=" in line and not line.startswith("#")
    )
    port = env.get("POSTGRES_HOST_PORT") or "5433"
    return f"postgresql://{env['POSTGRES_USER']}:{env['POSTGRES_PASSWORD']}@localhost:{port}/{env['POSTGRES_DB']}"


def _migrations() -> list[Path]:
    def version(path: Path):
        return [int(n) for n in re.match(r"V([\d_]+)__", path.name).group(1).split("_")]

    return sorted((ROOT / "db" / "migration").glob("V*__*.sql"), key=version)


@pytest.fixture(scope="session")
def test_database():
    """A new, empty database for this test run, deleted at the end.

    The tests never use the real database, so nothing in a test can change real recipes.
    """
    url = _database_url()
    try:
        admin = psycopg.connect(url, autocommit=True, connect_timeout=3) if url else None
    except psycopg.OperationalError:
        admin = None
    if admin is None:
        pytest.skip("Postgres is not running. Start it with `docker compose up -d postgres`.")

    name = f"tastyai_test_{uuid.uuid4().hex[:8]}"
    admin.execute(f"CREATE DATABASE {name}")
    try:
        yield make_conninfo(url, dbname=name)
    finally:
        admin.execute(f"DROP DATABASE {name} WITH (FORCE)")
        admin.close()


@pytest.fixture
def db(test_database):
    """A schema with the tables from the Flyway files, inside the test database."""
    schema = f"test_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(test_database, autocommit=True, options=f"-c search_path={schema},public") as conn:
        conn.execute(f"CREATE SCHEMA {schema}")
        for migration in _migrations():
            conn.execute(migration.read_text())
        yield conn
        conn.execute(f"DROP SCHEMA {schema} CASCADE")


@pytest.fixture
def db_url(db, test_database):
    """The address of the test schema from `db`, for code that opens its own connections."""
    schema = db.execute("SELECT current_schema()").fetchone()[0]
    return make_conninfo(test_database, options=f"-c search_path={schema},public")
