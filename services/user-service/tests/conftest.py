"""Test setup.

Real PostgreSQL, in a separate database (<DB_NAME>_test), re-created and
migrated with Alembic at the start of every run. Tables are emptied after each
test. RabbitMQ is off; the `published` fixture records publish() calls.
Passwords are hashed with the cheapest bcrypt cost so the tests stay fast.
"""
import os

BASE_DB = os.environ.get("DB_NAME", "user_db")
TEST_DB = os.environ.get("TEST_DB_NAME", f"{BASE_DB}_test")
if TEST_DB == BASE_DB:
    raise RuntimeError("TEST_DB_NAME must differ from DB_NAME: tests empty the tables")
os.environ["DB_NAME"] = TEST_DB
os.environ["JWT_SECRET"] = "test-secret-with-enough-length-1234567890"
os.environ["BCRYPT_ROUNDS"] = "4"
for _var in ("RABBITMQ_HOST", "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET",
             "FACEBOOK_CLIENT_ID", "FACEBOOK_CLIENT_SECRET"):
    os.environ.pop(_var, None)

from collections.abc import Callable, Iterator  # noqa: E402
from itertools import count  # noqa: E402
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

SERVICE_DIR = Path(__file__).resolve().parents[1]
TABLES = "family_invites, user_roles, families, users"
PASSWORD = "correct horse battery"


def _recreate_test_database() -> None:
    with psycopg.connect(
        host=settings.db_host, port=settings.db_port, user=settings.db_user,
        password=settings.db_password, dbname=BASE_DB, autocommit=True,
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
        conn.execute(text(f"TRUNCATE {TABLES} RESTART IDENTITY CASCADE"))


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(app) as c:
        yield c


@pytest.fixture
def published(monkeypatch) -> list[tuple[str, dict]]:
    sent: list[tuple[str, dict]] = []
    monkeypatch.setattr(events, "publish", lambda event, data: sent.append((event, data)))
    return sent


class Person:
    def __init__(self, client: TestClient, email: str, name: str):
        self.client, self.email, self.name = client, email, name
        r = client.post("/auth/register", json={"email": email, "password": PASSWORD, "full_name": name})
        assert r.status_code == 201, r.text
        self.id = r.json()["id"]
        self.login()

    def login(self) -> None:
        r = self.client.post("/auth/login", json={"email": self.email, "password": PASSWORD})
        assert r.status_code == 200, r.text
        self.token = r.json()["access_token"]

    @property
    def h(self) -> dict:
        return {"Authorization": f"Bearer {self.token}"}

    def use(self, response) -> None:
        """Take the new token from a create/join answer."""
        assert response.status_code in (200, 201), response.text
        self.token = response.json()["access_token"]


@pytest.fixture
def signup(client) -> Callable[..., Person]:
    numbers = count(1)

    def make(name: str = "Person") -> Person:
        n = next(numbers)
        return Person(client, f"person{n}@example.com", f"{name} {n}")

    return make


@pytest.fixture
def family(client, signup) -> tuple[Person, str]:
    """An admin with a family, and an invite code for it."""
    admin = signup("Admin")
    admin.use(client.post("/families", json={"name": "Home"}, headers=admin.h))
    code = client.post("/families/me/invites", headers=admin.h).json()["code"]
    return admin, code


@pytest.fixture
def member(client, signup, family) -> Person:
    """A second person who has joined the family as a member."""
    _, code = family
    person = signup("Member")
    person.use(client.post("/families/join", json={"code": code}, headers=person.h))
    return person
