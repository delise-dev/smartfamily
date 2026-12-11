"""Which events the service publishes. RabbitMQ itself is not needed: the
`published` fixture records what would be sent."""
import json
import uuid
from datetime import UTC, datetime
from decimal import Decimal

from app.events import EventPublisher, _json_default
from tests.helpers import ALICE, ALICE_ID, FAMILY, at_once


def names(published):
    return [name for name, _ in published]


def scopes(published):
    """(event, "total" or "category") for the limit events."""
    return [(name, "total" if data["category_id"] is None else "category")
            for name, data in published if name != "expense_added"]


def test_expense_added(client, published, make_budget, make_category, make_expense):
    budget = make_budget(total_limit="1000")
    category = make_category(budget["id"], limit_amount="1000")  # far from any limit

    expense = make_expense(budget["id"], amount="450.5", category_id=category["id"],
                           headers=ALICE)

    assert published == [("expense_added", {
        "family_id": uuid.UUID(FAMILY),
        "budget_id": uuid.UUID(budget["id"]),
        "expense_id": uuid.UUID(expense["id"]),
        "user_id": uuid.UUID(ALICE_ID),
        "category_id": uuid.UUID(category["id"]),
        "amount": Decimal("450.50"),
        "currency": "UAH",
    })]


def test_warning_when_crossing_80_percent_of_the_total(published, make_budget, make_expense):
    budget = make_budget(total_limit="100")
    make_expense(budget["id"], amount="79")
    assert scopes(published) == []

    make_expense(budget["id"], amount="1")  # exactly 80%

    assert scopes(published) == [("budget_limit_warning", "total")]
    warning = published[-1][1]
    assert warning["limit"] == Decimal("100.00")
    assert warning["spent"] == Decimal("80.00")


def test_no_repeat_while_above_the_threshold(published, make_budget, make_expense):
    budget = make_budget(total_limit="100")
    make_expense(budget["id"], amount="85")
    make_expense(budget["id"], amount="5")

    assert scopes(published) == [("budget_limit_warning", "total")]


def test_exceeded_only_above_100_percent(published, make_budget, make_expense):
    budget = make_budget(total_limit="100")
    make_expense(budget["id"], amount="90")
    make_expense(budget["id"], amount="10")  # exactly 100%: not over yet
    assert scopes(published) == [("budget_limit_warning", "total")]

    make_expense(budget["id"], amount="0.01")

    assert scopes(published)[-1] == ("budget_limit_exceeded", "total")


def test_jump_past_both_thresholds_sends_only_exceeded(published, make_budget, make_expense):
    budget = make_budget(total_limit="100")

    make_expense(budget["id"], amount="150")

    assert names(published) == ["expense_added", "budget_limit_exceeded"]


def test_category_limit(published, make_budget, make_category, make_expense):
    budget = make_budget(total_limit="1000")
    food = make_category(budget["id"], limit_amount="50")

    make_expense(budget["id"], amount="45", category_id=food["id"])

    assert scopes(published) == [("budget_limit_warning", "category")]
    assert published[-1][1]["category_id"] == uuid.UUID(food["id"])
    assert published[-1][1]["limit"] == Decimal("50.00")


def test_total_and_category_in_one_expense(published, make_budget, make_category, make_expense):
    budget = make_budget(total_limit="100")
    food = make_category(budget["id"], limit_amount="50")

    make_expense(budget["id"], amount="90", category_id=food["id"])

    assert sorted(scopes(published)) == [("budget_limit_exceeded", "category"),
                                         ("budget_limit_warning", "total")]


def test_update_can_cross_a_limit_without_expense_added(client, published, make_budget,
                                                        make_category, make_expense):
    budget = make_budget(total_limit="1000")
    food = make_category(budget["id"], limit_amount="50")
    expense = make_expense(budget["id"], amount="10")
    published.clear()

    # Moving the expense into a category and raising it pushes that category over.
    client.patch(f"/budgets/{budget['id']}/expenses/{expense['id']}",
                 json={"version": 1, "amount": "60", "category_id": food["id"]})

    assert names(published) == ["budget_limit_exceeded"]
    assert published[0][1]["category_id"] == uuid.UUID(food["id"])


def test_crossing_again_after_dropping_below(client, published, make_budget, make_expense):
    budget = make_budget(total_limit="100")
    first = make_expense(budget["id"], amount="85")
    client.delete(f"/budgets/{budget['id']}/expenses/{first['id']}")

    make_expense(budget["id"], amount="85")

    assert scopes(published) == [("budget_limit_warning", "total")] * 2


def test_failed_requests_publish_nothing(client, published, make_budget, make_expense):
    budget = make_budget(total_limit="100")
    expense = make_expense(budget["id"], amount="10")
    published.clear()

    stale = client.patch(f"/budgets/{budget['id']}/expenses/{expense['id']}",
                         json={"version": 5, "amount": "99"})
    invalid = client.post(f"/budgets/{budget['id']}/expenses", json={"amount": "-1"})

    assert (stale.status_code, invalid.status_code) == (409, 422)
    assert published == []


def test_simultaneous_expenses_send_exactly_one_warning(client, published, make_budget):
    # 5 x 17 = 85%, so exactly one of them crosses 80%. Without the budget row
    # lock, requests miss each other's expenses: often no warning, or several.
    # It is a race, so one round catches a missing lock only about 2 times in 3;
    # three rounds catch it almost always.
    for _ in range(3):
        published.clear()
        url = f"/budgets/{make_budget(total_limit='100')['id']}/expenses"

        statuses = at_once(*[lambda: client.post(url, json={"amount": "17"}).status_code] * 5)

        assert statuses == [201] * 5
        assert scopes(published) == [("budget_limit_warning", "total")]


# --- The message format (no RabbitMQ needed) ---------------------------------

def test_json_format_of_values():
    value = {
        "id": uuid.UUID("00000000-0000-0000-0000-000000000001"),
        "amount": Decimal("450.5"),
        "at": datetime(2026, 12, 10, 14, 30, tzinfo=UTC),
    }

    assert json.loads(json.dumps(value, default=_json_default)) == {
        "id": "00000000-0000-0000-0000-000000000001",
        "amount": "450.50",
        "at": "2026-12-10T14:30:00Z",
    }


def test_publisher_without_rabbitmq_host_does_nothing():
    # Skip __init__ (it registers a Gauge, which may exist only once), so the
    # instance has no queue at all: publish() must return before touching it.
    publisher = EventPublisher.__new__(EventPublisher)

    assert publisher.enabled is False  # RABBITMQ_HOST is unset in conftest.py
    publisher.publish("expense_added", {})  # no AttributeError: nothing was queued
