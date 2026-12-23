"""Events received from other services (app/consumer.py).

RabbitMQ isn't needed: handle_message() is what the consumer thread calls for every
message, so these tests call it with the same bytes RabbitMQ would deliver.
"""
import json
import uuid

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import OperationalError

from app import consumer
from app.consumer import FAILED, IGNORED, INVALID, OK, RETRY, handle_message
from app.database import engine
from app.errors import DATABASE_UNAVAILABLE_DETAIL
from app.models import AuditLog
from tests.helpers import FAMILY, OTHER_FAMILY

LAST_MEMBER = "00000000-0000-0000-0000-0000000000b1"


def family_left(family_id: str = FAMILY, family_deleted: bool = True, **data) -> bytes:
    """A `family_left` message exactly as user-service sends it."""
    return json.dumps({
        "event": "family_left",
        "event_id": str(uuid.uuid4()),
        "occurred_at": "2026-12-23T18:00:00Z",
        "data": {"family_id": family_id, "user_id": LAST_MEMBER,
                 "family_deleted": family_deleted} | data,
    }).encode()


def count(table: str) -> int:
    with engine.connect() as conn:
        return conn.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()


@pytest.fixture
def family_data(client, make_budget, make_category, make_expense) -> dict:
    """Two budgets of the family with categories, expenses and a planned expense,
    and one budget of another family that must never be touched."""
    first = make_budget(name="November", period_start="2026-11-01", period_end="2026-11-30")
    second = make_budget()
    category = make_category(second["id"])
    make_expense(first["id"])
    make_expense(second["id"], category_id=category["id"])
    response = client.post(f"/budgets/{second['id']}/planned-expenses",
                           json={"description": "Rent", "amount": "300.00", "due_date": "2026-12-05"})
    assert response.status_code == 201, response.text
    other = make_budget(headers=OTHER_FAMILY)
    make_expense(other["id"], headers=OTHER_FAMILY)
    return {"budgets": [first, second], "other": other}


# --- family_left ----------------------------------------------------------------

def test_deleted_family_loses_all_its_budget_data(client, family_data):
    assert handle_message("family_left", family_left()) == OK

    assert client.get("/budgets").json() == []
    for budget in family_data["budgets"]:
        assert client.get(f"/budgets/{budget['id']}").status_code == 404
    # Only the other family's rows are left: the cascade removed categories,
    # expenses and planned expenses of the deleted family.
    assert count("budgets") == 1
    assert count("expenses") == 1
    assert count("categories") == 0
    assert count("planned_expenses") == 0


def test_other_families_are_not_touched(client, family_data):
    handle_message("family_left", family_left())

    other = family_data["other"]
    response = client.get(f"/budgets/{other['id']}/balance", headers=OTHER_FAMILY)
    assert response.status_code == 200
    assert response.json()["spent"] == "10.00"


def test_deletion_is_in_the_audit_log_of_the_member_who_left(client, family_data):
    handle_message("family_left", family_left())

    with engine.connect() as conn:
        rows = conn.execute(
            select(AuditLog.budget_id, AuditLog.user_id)
            .where(AuditLog.action == "delete", AuditLog.entity_type == "budget")
        ).all()
    assert {str(budget_id) for budget_id, _ in rows} == {b["id"] for b in family_data["budgets"]}
    assert {str(user_id) for _, user_id in rows} == {LAST_MEMBER}
    # The earlier history is kept: the audit log is append-only.
    with engine.connect() as conn:
        creates = conn.execute(
            select(func.count()).select_from(AuditLog).where(AuditLog.action == "create")
        ).scalar_one()
    assert creates > 0


def test_member_leaving_an_existing_family_changes_nothing(client, family_data):
    assert handle_message("family_left", family_left(family_deleted=False)) == OK

    assert len(client.get("/budgets").json()) == 2
    assert count("expenses") == 3


def test_the_same_event_twice_is_harmless(client, family_data):
    """RabbitMQ delivers "at least once": a repeated message must not fail."""
    body = family_left()
    assert handle_message("family_left", body) == OK
    assert handle_message("family_left", body) == OK
    assert count("budgets") == 1


def test_family_without_budgets(client):
    assert handle_message("family_left", family_left(family_id=str(uuid.uuid4()))) == OK


# --- what happens to each kind of message ---------------------------------------

@pytest.mark.parametrize("body", [
    b"not json",
    b"[]",
    json.dumps({"event": "family_left"}).encode(),                      # no data
    json.dumps({"event": "family_left", "data": "text"}).encode(),      # data not an object
    family_left(family_id="not-a-uuid"),
    family_left(family_deleted="maybe"),
    json.dumps({"event": "family_left", "data": {"family_id": FAMILY}}).encode(),  # fields missing
])
def test_broken_messages_go_to_the_dead_letter_queue(client, family_data, body):
    assert handle_message("family_left", body) == INVALID
    assert count("budgets") == 3  # nothing was deleted


def test_unknown_events_are_ignored():
    assert handle_message("user_created", b"{}") == IGNORED


def test_database_outage_means_retry(monkeypatch):
    def unreachable(*_, **__):
        raise OperationalError("SELECT", {}, Exception("connection refused"))

    monkeypatch.setattr(consumer, "delete_family_budgets", unreachable)
    assert handle_message("family_left", family_left()) == RETRY


def test_unexpected_error_is_not_retried_forever(monkeypatch):
    def bug(*_, **__):
        raise RuntimeError("a bug")

    monkeypatch.setattr(consumer, "delete_family_budgets", bug)
    assert handle_message("family_left", family_left()) == FAILED


def test_consumer_is_off_without_rabbitmq():
    # conftest removes RABBITMQ_HOST, as in a local run without RabbitMQ
    assert consumer.consumer.enabled is False


# --- the API when the database is down -------------------------------------------

def test_database_outage_answers_503_json(client):
    from app.database import get_db
    from main import app

    def unreachable_db():
        raise OperationalError("SELECT 1", {}, Exception("connection refused"))

    app.dependency_overrides[get_db] = unreachable_db
    try:
        response = client.get("/budgets")
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 503
    assert response.json() == {"detail": DATABASE_UNAVAILABLE_DETAIL}
    assert response.headers["retry-after"] == "5"
