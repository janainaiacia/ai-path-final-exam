"""A throwaway schema in the local Postgres, for the tests that need a database.

The schema gets the same tables as the real database, from the Flyway files.
It is dropped after the test. The tests are skipped when Postgres is not running.
"""

import os
import re
import uuid
from pathlib import Path

import psycopg
import pytest

ROOT = Path(__file__).resolve().parents[2]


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


@pytest.fixture
def db():
    url = _database_url()
    try:
        admin = psycopg.connect(url, autocommit=True, connect_timeout=3) if url else None
    except psycopg.OperationalError:
        admin = None
    if admin is None:
        pytest.skip("Postgres is not running. Start it with `docker compose up -d postgres flyway`.")

    schema = f"test_{uuid.uuid4().hex[:8]}"
    admin.execute(f"CREATE SCHEMA {schema}")
    try:
        with psycopg.connect(url, autocommit=True, options=f"-c search_path={schema},public") as conn:
            for migration in _migrations():
                conn.execute(migration.read_text())
            yield conn
    finally:
        admin.execute(f"DROP SCHEMA {schema} CASCADE")
        admin.close()
