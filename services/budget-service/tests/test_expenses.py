from datetime import UTC, datetime, timedelta

import pytest

from tests.helpers import ALICE, ALICE_ID, OTHER_FAMILY, USER, at_once


def _parse(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def test_create_expense_with_only_amount(client, make_budget):
    budget = make_budget()

    response = client.post(f"/budgets/{budget['id']}/expenses", json={"amount": 450.5})

    assert response.status_code == 201
    expense = response.json()
    assert expense["amount"] == "450.50"
    assert expense["user_id"] == USER
    assert expense["category_id"] is None
    assert expense["description"] is None
    assert expense["version"] == 1
    assert abs(_parse(expense["spent_at"]) - datetime.now(UTC)) < timedelta(minutes=1)


def test_expense_user_comes_from_the_request(make_budget, make_expense):
    expense = make_expense(make_budget()["id"], headers=ALICE)
    assert expense["user_id"] == ALICE_ID


@pytest.mark.parametrize(("sent", "stored"), [
    ("2026-12-10T16:30:00+02:00", datetime(2026, 12, 10, 14, 30, tzinfo=UTC)),
    ("2026-12-10T14:30:00", datetime(2026, 12, 10, 14, 30, tzinfo=UTC)),  # no zone = UTC
])
def test_times_are_stored_and_returned_in_utc(make_budget, make_expense, sent, stored):
    expense = make_expense(make_budget()["id"], spent_at=sent)

    assert _parse(expense["spent_at"]) == stored
    assert _parse(expense["spent_at"]).utcoffset() == timedelta(0)


@pytest.mark.parametrize("body", [
    {"amount": "0"},
    {"amount": "-1"},
    {"amount": "1.001"},
    {},
    {"amount": "1", "user_id": USER},  # comes from the request, not the body
])
def test_create_expense_rejects_invalid_data(client, make_budget, body):
    assert client.post(f"/budgets/{make_budget()['id']}/expenses", json=body).status_code == 422


def test_category_must_be_from_the_same_budget(client, make_budget, make_category):
    budget, other = make_budget(), make_budget()
    foreign = make_category(other["id"])

    response = client.post(f"/budgets/{budget['id']}/expenses",
                           json={"amount": "1", "category_id": foreign["id"]})

    assert response.status_code == 422


def test_list_newest_first_with_filters_and_paging(client, make_budget, make_category,
                                                   make_expense):
    budget = make_budget()
    food = make_category(budget["id"])
    old = make_expense(budget["id"], spent_at="2026-12-01T10:00:00Z", category_id=food["id"])
    mid = make_expense(budget["id"], spent_at="2026-12-05T10:00:00Z", headers=ALICE)
    new = make_expense(budget["id"], spent_at="2026-12-09T10:00:00Z", category_id=food["id"])
    url = f"/budgets/{budget['id']}/expenses"

    def ids(**params):
        return [e["id"] for e in client.get(url, params=params).json()]

    assert ids() == [new["id"], mid["id"], old["id"]]
    assert ids(category_id=food["id"]) == [new["id"], old["id"]]
    assert ids(user_id=ALICE_ID) == [mid["id"]]
    assert ids(limit=1, offset=1) == [mid["id"]]
    assert client.get(url, params={"limit": 501}).status_code == 422


def test_update_expense_can_clear_category_and_description(client, make_budget, make_category,
                                                           make_expense):
    budget = make_budget()
    category = make_category(budget["id"])
    expense = make_expense(budget["id"], category_id=category["id"], description="Groceries")

    response = client.patch(f"/budgets/{budget['id']}/expenses/{expense['id']}",
                            json={"version": 1, "category_id": None, "description": None})

    assert response.status_code == 200
    assert response.json()["category_id"] is None
    assert response.json()["description"] is None
    assert response.json()["version"] == 2


@pytest.mark.parametrize("field", ["amount", "spent_at"])
def test_update_expense_rejects_null_in_required_fields(client, make_budget, make_expense, field):
    budget = make_budget()
    expense = make_expense(budget["id"])

    response = client.patch(f"/budgets/{budget['id']}/expenses/{expense['id']}",
                            json={"version": 1, field: None})

    assert response.status_code == 422


def test_concurrent_expense_updates_one_wins(client, make_budget, make_expense):
    budget = make_budget()
    expense = make_expense(budget["id"])
    url = f"/budgets/{budget['id']}/expenses/{expense['id']}"

    def update(amount):
        return lambda: client.patch(url, json={"version": 1, "amount": amount}).status_code

    assert sorted(at_once(update("20"), update("30"))) == [200, 409]


def test_delete_expense(client, make_budget, make_expense):
    budget = make_budget()
    expense = make_expense(budget["id"])
    url = f"/budgets/{budget['id']}/expenses/{expense['id']}"

    assert client.delete(url).status_code == 204
    assert client.delete(url).status_code == 404


def test_other_family_cannot_see_or_change_expenses(client, make_budget, make_expense):
    budget = make_budget()
    expense = make_expense(budget["id"])
    url = f"/budgets/{budget['id']}/expenses"

    assert client.get(url, headers=OTHER_FAMILY).status_code == 404
    assert client.post(url, json={"amount": "1"}, headers=OTHER_FAMILY).status_code == 404
    assert client.patch(f"{url}/{expense['id']}", json={"version": 1, "amount": "1"},
                        headers=OTHER_FAMILY).status_code == 404
    assert client.delete(f"{url}/{expense['id']}", headers=OTHER_FAMILY).status_code == 404
