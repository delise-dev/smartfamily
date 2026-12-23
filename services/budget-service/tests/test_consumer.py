"""Events received from other services (app/consumer.py).

RabbitMQ isn't needed: handle_message() is what the consumer thread calls for every
message, so these tests call it with the same bytes RabbitMQ would deliver.
"""
import json
import time
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import OperationalError

from app import consumer
from app.consumer import FAILED, IGNORED, INVALID, OK, RETRY, handle_message
from app.database import engine
from app.auth import LEFT_FAMILY_DETAIL
from app.errors import DATABASE_UNAVAILABLE_DETAIL
from app.models import AuditLog
from tests.helpers import ALICE, ALICE_ID, FAMILY, OTHER_FAMILY, auth

LAST_MEMBER = "00000000-0000-0000-0000-0000000000b1"


def family_left(family_id: str = FAMILY, family_deleted: bool = True, user_id: str = LAST_MEMBER,
                occurred_at: datetime | None = None, **data) -> bytes:
    """A `family_left` message exactly as user-service sends it (by default: just now)."""
    when = occurred_at or datetime.now(UTC)
    return json.dumps({
        "event": "family_left",
        "event_id": str(uuid.uuid4()),
        "occurred_at": when.isoformat().replace("+00:00", "Z"),
        "data": {"family_id": family_id, "user_id": user_id,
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


def test_member_leaving_an_existing_family_keeps_the_budgets(client, family_data):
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



# --- a member who left loses access ------------------------------------------------
# Tokens are checked without user-service, so only the family_left event tells
# budget-service that a token for this family is no longer good.

def token_issued(seconds_ago: int, **claims) -> dict[str, str]:
    return auth(iat=int(time.time()) - seconds_ago, **claims)


def test_member_who_left_loses_access_at_once(client, make_budget):
    budget = make_budget()
    assert client.get(f"/budgets/{budget['id']}", headers=ALICE).status_code == 200

    handle_message("family_left", family_left(user_id=ALICE_ID, family_deleted=False))

    for request in (
        lambda: client.get("/budgets", headers=ALICE),
        lambda: client.get(f"/budgets/{budget['id']}/report", headers=ALICE),
        lambda: client.post(f"/budgets/{budget['id']}/expenses", json={"amount": "5.00"}, headers=ALICE),
    ):
        response = request()
        assert response.status_code == 401
        assert response.json() == {"detail": LEFT_FAMILY_DETAIL}
        assert response.headers["www-authenticate"] == "Bearer"


def test_other_members_keep_access(client, make_budget):
    make_budget()
    handle_message("family_left", family_left(user_id=ALICE_ID, family_deleted=False))

    assert client.get("/budgets").status_code == 200  # the default user, same family


def test_member_who_rejoined_works_with_the_new_token(client, make_budget):
    make_budget()
    left = datetime.now(UTC) - timedelta(minutes=5)
    handle_message("family_left", family_left(user_id=ALICE_ID, family_deleted=False, occurred_at=left))

    old_token = token_issued(seconds_ago=600, sub=ALICE_ID, role="member")
    new_token = token_issued(seconds_ago=60, sub=ALICE_ID, role="member")  # after rejoining
    assert client.get("/budgets", headers=old_token).status_code == 401
    assert client.get("/budgets", headers=new_token).status_code == 200


def test_leaving_one_family_doesnt_affect_another(client, make_budget):
    handle_message("family_left", family_left(user_id=ALICE_ID, family_deleted=False))

    other_family = token_issued(seconds_ago=600, sub=ALICE_ID, role="member",
                                family_id="00000000-0000-0000-0000-0000000000f2")
    assert client.get("/budgets", headers=other_family).status_code == 200


def test_token_without_issue_time_is_refused_after_leaving(client):
    no_iat = auth(sub=ALICE_ID, role="member", iat=None)
    assert client.get("/budgets", headers=no_iat).status_code == 200  # no departure: fine

    handle_message("family_left", family_left(user_id=ALICE_ID, family_deleted=False))
    assert client.get("/budgets", headers=no_iat).status_code == 401


def test_last_member_of_a_deleted_family_loses_access_too(client, family_data):
    """Otherwise their old token could still create budgets for a family that is gone."""
    handle_message("family_left", family_left(user_id=LAST_MEMBER))

    old_token = token_issued(seconds_ago=60, sub=LAST_MEMBER)
    assert client.post("/budgets", headers=old_token, json={
        "name": "Ghost", "period_start": "2026-12-01", "period_end": "2026-12-31",
        "total_limit": "100.00",
    }).status_code == 401


def test_an_older_event_arriving_late_doesnt_shorten_the_block(client):
    """Events can arrive out of order; the latest departure wins."""
    now = datetime.now(UTC)
    handle_message("family_left", family_left(user_id=ALICE_ID, family_deleted=False, occurred_at=now))
    handle_message("family_left", family_left(user_id=ALICE_ID, family_deleted=False,
                                              occurred_at=now - timedelta(hours=1)))

    issued_between = token_issued(seconds_ago=60, sub=ALICE_ID, role="member")
    assert client.get("/budgets", headers=issued_between).status_code == 401


def test_old_departures_are_cleaned_up(client):
    """After a day every token issued before the departure has expired: the row isn't needed."""
    with engine.begin() as conn:
        conn.execute(text(
            "INSERT INTO family_departures (user_id, family_id, left_at) "
            "VALUES (:user, :family, now() - interval '2 days')"
        ), {"user": ALICE_ID, "family": FAMILY})

    handle_message("family_left", family_left(user_id=LAST_MEMBER, family_deleted=False))

    with engine.connect() as conn:
        users = conn.execute(text("SELECT user_id::text FROM family_departures")).scalars().all()
    assert users == [LAST_MEMBER]  # the two-day-old departure is gone


# --- what happens to each kind of message ---------------------------------------

@pytest.mark.parametrize("body", [
    b"not json",
    b"[]",
    json.dumps({"event": "family_left"}).encode(),                      # no data
    json.dumps({"event": "family_left", "data": "text"}).encode(),      # data not an object
    family_left(family_id="not-a-uuid"),
    family_left(family_deleted="maybe"),
    json.dumps({"event": "family_left", "data": {"family_id": FAMILY}}).encode(),  # fields missing
    json.dumps({"event": "family_left", "data": {"family_id": FAMILY, "user_id": LAST_MEMBER,
                                                 "family_deleted": True}}).encode(),  # no occurred_at
    family_left(occurred_at=datetime(2026, 12, 23, 18, 0)),           # time without a timezone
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


def test_retry_leaves_no_half_done_changes(client, family_data, monkeypatch):
    """The departure and the deletion are one transaction: if the deletion fails,
    the departure isn't saved either, and the retried event does both."""
    def unreachable(*_, **__):
        raise OperationalError("DELETE", {}, Exception("connection lost"))

    monkeypatch.setattr(consumer, "delete_family_budgets", unreachable)
    assert handle_message("family_left", family_left()) == RETRY
    assert count("family_departures") == 0
    assert count("budgets") == 3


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
