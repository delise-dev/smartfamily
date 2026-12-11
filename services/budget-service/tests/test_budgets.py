from datetime import date, timedelta

import pytest

from tests.helpers import FAMILY, MISSING_ID, OTHER_FAMILY, USER, at_once


def test_create_budget(client):
    response = client.post("/budgets", json={
        "name": "  December  ",
        "period_start": "2026-12-01",
        "period_end": "2026-12-31",
        "total_limit": 30000,
    })

    assert response.status_code == 201
    budget = response.json()
    assert budget["name"] == "December"  # whitespace stripped
    assert budget["total_limit"] == "30000.00"  # money is returned as a string
    assert budget["currency"] == "UAH"  # default
    assert budget["version"] == 1
    assert budget["family_id"] == FAMILY
    assert budget["created_by"] == USER


@pytest.mark.parametrize("change", [
    {"period_end": "2026-11-30"},  # before period_start
    {"total_limit": "0"},
    {"total_limit": "-5"},
    {"total_limit": "1.234"},  # more than 2 decimal places
    {"currency": "uah"},
    {"name": ""},
    {"family_id": FAMILY},  # not accepted in the body
])
def test_create_budget_rejects_invalid_data(client, change):
    body = {"name": "B", "period_start": "2026-12-01", "period_end": "2026-12-31",
            "total_limit": "100"} | change
    assert client.post("/budgets", json=body).status_code == 422


def test_list_shows_only_own_family(client, make_budget):
    mine = make_budget(name="Mine")
    make_budget(name="Theirs", headers=OTHER_FAMILY)

    names = [b["name"] for b in client.get("/budgets").json()]

    assert names == [mine["name"]]


def test_list_active_filter(client, make_budget):
    today = date.today()
    current = make_budget(name="Current", period_start=str(today - timedelta(days=1)),
                          period_end=str(today + timedelta(days=1)))
    past = make_budget(name="Past", period_start=str(today - timedelta(days=60)),
                       period_end=str(today - timedelta(days=31)))

    active = client.get("/budgets", params={"active": "true"}).json()
    inactive = client.get("/budgets", params={"active": "false"}).json()

    assert [b["id"] for b in active] == [current["id"]]
    assert [b["id"] for b in inactive] == [past["id"]]


def test_get_budget_includes_categories_sorted_by_name(client, make_budget, make_category):
    budget = make_budget()
    make_category(budget["id"], name="Transport")
    make_category(budget["id"], name="Food")

    response = client.get(f"/budgets/{budget['id']}")

    assert response.status_code == 200
    assert [c["name"] for c in response.json()["categories"]] == ["Food", "Transport"]


def test_update_budget_increments_version(client, make_budget):
    budget = make_budget()

    response = client.patch(f"/budgets/{budget['id']}",
                            json={"version": 1, "total_limit": "1500"})

    assert response.status_code == 200
    assert response.json()["total_limit"] == "1500.00"
    assert response.json()["version"] == 2
    assert response.json()["name"] == budget["name"]  # untouched


def test_update_with_stale_version_is_409(client, make_budget):
    budget = make_budget()
    client.patch(f"/budgets/{budget['id']}", json={"version": 1, "name": "First"})

    response = client.patch(f"/budgets/{budget['id']}", json={"version": 1, "name": "Second"})

    assert response.status_code == 409
    assert response.json()["current_version"] == 2
    assert client.get(f"/budgets/{budget['id']}").json()["name"] == "First"


def test_concurrent_updates_one_wins(client, make_budget):
    budget = make_budget()

    def update(name):
        return lambda: client.patch(f"/budgets/{budget['id']}",
                                    json={"version": 1, "name": name}).status_code

    assert sorted(at_once(update("A"), update("B"))) == [200, 409]
    assert client.get(f"/budgets/{budget['id']}").json()["version"] == 2


@pytest.mark.parametrize("body", [
    {"version": 1, "name": None},  # null is not allowed here
    {"version": 1, "period_end": "2026-11-01"},  # would end before it starts
    {"version": 1, "family_id": FAMILY},
    {"name": "No version"},
])
def test_update_rejects_invalid_data(client, make_budget, body):
    budget = make_budget()
    assert client.patch(f"/budgets/{budget['id']}", json=body).status_code == 422


def test_delete_budget_deletes_its_categories_and_expenses(client, make_budget, make_category,
                                                           make_expense):
    budget = make_budget()
    category = make_category(budget["id"])
    make_expense(budget["id"], category_id=category["id"])

    assert client.delete(f"/budgets/{budget['id']}").status_code == 204

    assert client.get(f"/budgets/{budget['id']}").status_code == 404
    assert client.get(f"/budgets/{budget['id']}/expenses").status_code == 404


def test_other_family_gets_404(client, make_budget):
    budget = make_budget()
    url = f"/budgets/{budget['id']}"

    assert client.get(url, headers=OTHER_FAMILY).status_code == 404
    assert client.patch(url, json={"version": 1, "name": "X"}, headers=OTHER_FAMILY).status_code == 404
    assert client.delete(url, headers=OTHER_FAMILY).status_code == 404
    assert client.get(url).status_code == 200  # still there


def test_unknown_budget_is_404(client):
    assert client.get(f"/budgets/{MISSING_ID}").status_code == 404
