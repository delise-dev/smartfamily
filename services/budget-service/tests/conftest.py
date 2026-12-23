"""Test setup.

Tests run against a real PostgreSQL (row locks, JSONB and version checks
can't be faked well), but in a separate database: <DB_NAME>_test on the same
server. It is dropped, re-created and migrated with Alembic at the start of
every run, so the migrations are tested too. Tables are emptied after each test.

RabbitMQ is switched off; the `published` fixture records publish() calls.
"""
import os

# --- Point the app at the test database before anything from app/ is imported.
BASE_DB = os.environ.get("DB_NAME", "budget_db")
TEST_DB = os.environ.get("TEST_DB_NAME", f"{BASE_DB}_test")
if TEST_DB == BASE_DB:
    raise RuntimeError("TEST_DB_NAME must differ from DB_NAME: tests empty the tables")
os.environ["DB_NAME"] = TEST_DB
os.environ["JWT_SECRET"] = "test-only-secret-with-enough-length-0123456789"
os.environ.pop("RABBITMQ_HOST", None)  # events off (see app/events.py)

from collections.abc import Callable, Iterator  # noqa: E402
from pathlib import Path  # noqa: E402

import psycopg  # noqa: E402
import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from psycopg import sql  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app import events  # noqa: E402
from app.config import settings  # noqa: E402
from app.database import engine  # noqa: E402
from main import app  # noqa: E402
from tests.helpers import DEFAULT_USER  # noqa: E402

SERVICE_DIR = Path(__file__).resolve().parents[1]
TABLES = "audit_log, planned_expenses, expenses, categories, budgets, family_departures"


def _recreate_test_database() -> None:
    with psycopg.connect(
        host=settings.db_host,
        port=settings.db_port,
        user=settings.db_user,
        password=settings.db_password,
        dbname=BASE_DB,
        autocommit=True,
    ) as conn:
        name = sql.Identifier(TEST_DB)
        conn.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(name))
        conn.execute(sql.SQL("CREATE DATABASE {}").format(name))


@pytest.fixture(scope="session", autouse=True)
def database() -> Iterator[None]:
    _recreate_test_database()
    config = Config(str(SERVICE_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(SERVICE_DIR / "migrations"))
    command.upgrade(config, "head")
    yield
    engine.dispose()


@pytest.fixture(autouse=True)
def clean_tables() -> Iterator[None]:
    yield
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {TABLES} RESTART IDENTITY"))


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(app, headers=DEFAULT_USER) as c:
        yield c


@pytest.fixture
def published(monkeypatch) -> list[tuple[str, dict]]:
    """Events the service publishes during the test, as (name, data)."""
    sent: list[tuple[str, dict]] = []
    monkeypatch.setattr(events, "publish", lambda event, data: sent.append((event, data)))
    return sent


# --- Factories: create data through the API, assert it worked, return the JSON.

@pytest.fixture
def make_budget(client) -> Callable[..., dict]:
    def make(headers: dict | None = None, **fields) -> dict:
        body = {
            "name": "December",
            "period_start": "2026-12-01",
            "period_end": "2026-12-31",
            "total_limit": "1000.00",
        } | fields
        response = client.post("/budgets", json=body, headers=headers or {})
        assert response.status_code == 201, response.text
        return response.json()

    return make


@pytest.fixture
def make_category(client) -> Callable[..., dict]:
    def make(budget_id: str, name: str = "Food", limit_amount: str = "500.00",
             headers: dict | None = None) -> dict:
        response = client.post(
            f"/budgets/{budget_id}/categories",
            json={"name": name, "limit_amount": limit_amount},
            headers=headers or {},
        )
        assert response.status_code == 201, response.text
        return response.json()

    return make


@pytest.fixture
def make_expense(client) -> Callable[..., dict]:
    def make(budget_id: str, headers: dict | None = None, **fields) -> dict:
        body = {"amount": "10.00"} | fields
        response = client.post(f"/budgets/{budget_id}/expenses", json=body, headers=headers or {})
        assert response.status_code == 201, response.text
        return response.json()

    return make
