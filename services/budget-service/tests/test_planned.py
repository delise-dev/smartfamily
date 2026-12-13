from collections.abc import Callable
from datetime import date

import pytest

from app.services.planned import add_months
from tests.helpers import ALICE, ALICE_ID, OTHER_FAMILY, USER, at_once


@pytest.fixture
def make_planned(client) -> Callable[..., dict]:
    def make(budget_id: str, headers: dict | None = None, **fields) -> dict:
        body = {"description": "Rent", "amount": "300.00", "due_date": "2026-12-05"} | fields
        response = client.post(f"/budgets/{budget_id}/planned-expenses", json=body,
                               headers=headers or {})
        assert response.status_code == 201, response.text
        return response.json()

    return make


def _url(budget: dict, planned: dict | None = None, action: str = "") -> str:
    url = f"/budgets/{budget['id']}/planned-expenses"
    if planned is not None:
        url += f"/{planned['id']}"
    return url + (f"/{action}" if action else "")


# --- create, list, update, delete -------------------------------------------

def test_create_planned_expense(make_budget, make_planned):
    planned = make_planned(make_budget()["id"], headers=ALICE)

    assert planned["description"] == "Rent"
    assert planned["amount"] == "300.00"
    assert planned["due_date"] == "2026-12-05"
    assert planned["recurrence"] == "none"
    assert planned["status"] == "planned"
    assert planned["category_id"] is None
    assert planned["expense_id"] is None
    assert planned["created_by"] == ALICE_ID
    assert planned["version"] == 1


@pytest.mark.parametrize("body", [
    {"amount": "300", "due_date": "2026-12-05"},  # no description
    {"description": "Rent", "amount": "0", "due_date": "2026-12-05"},
    {"description": "Rent", "amount": "300", "due_date": "2026-11-30"},  # before the period
    {"description": "Rent", "amount": "300", "due_date": "2027-01-01"},  # after the period
    {"description": "Rent", "amount": "300", "due_date": "2026-12-05", "recurrence": "weekly"},
    {"description": "Rent", "amount": "300", "due_date": "2026-12-05", "status": "paid"},
])
def test_create_planned_rejects_invalid_data(client, make_budget, body):
    response = client.post(_url(make_budget()), json=body)
    assert response.status_code == 422


def test_planned_category_must_be_from_the_same_budget(client, make_budget, make_category):
    budget = make_budget()
    foreign = make_category(make_budget()["id"])

    response = client.post(_url(budget), json={
        "description": "Rent", "amount": "1", "due_date": "2026-12-05", "category_id": foreign["id"],
    })

    assert response.status_code == 422


def test_list_soonest_first_with_filters(client, make_budget, make_category, make_planned):
    budget = make_budget()
    food = make_category(budget["id"])
    late = make_planned(budget["id"], due_date="2026-12-20")
    early = make_planned(budget["id"], due_date="2026-12-02", category_id=food["id"])
    client.post(_url(budget, late, "skip"), json={"version": 1})

    def ids(query: str = "") -> list[str]:
        return [p["id"] for p in client.get(_url(budget) + query).json()]

    assert ids() == [early["id"], late["id"]]
    assert ids("?status=planned") == [early["id"]]
    assert ids("?status=skipped") == [late["id"]]
    assert ids(f"?category_id={food['id']}") == [early["id"]]


def test_any_member_can_update_with_current_version(client, make_budget, make_planned):
    budget = make_budget()
    planned = make_planned(budget["id"])  # created by the default user

    response = client.patch(_url(budget, planned), headers=ALICE,
                            json={"version": 1, "amount": "320", "due_date": "2026-12-06"})

    assert response.status_code == 200
    assert response.json()["amount"] == "320.00"
    assert response.json()["due_date"] == "2026-12-06"
    assert response.json()["version"] == 2


def test_update_with_stale_version_is_409(client, make_budget, make_planned):
    budget = make_budget()
    planned = make_planned(budget["id"])
    client.patch(_url(budget, planned), json={"version": 1, "amount": "1"})

    response = client.patch(_url(budget, planned), json={"version": 1, "amount": "2"})

    assert response.status_code == 409
    assert response.json()["current_version"] == 2


def test_update_can_clear_category_but_not_other_fields(client, make_budget, make_category,
                                                         make_planned):
    budget = make_budget()
    planned = make_planned(budget["id"], category_id=make_category(budget["id"])["id"])

    cleared = client.patch(_url(budget, planned), json={"version": 1, "category_id": None})
    assert cleared.status_code == 200
    assert cleared.json()["category_id"] is None

    for field in ("description", "amount", "due_date", "recurrence"):
        response = client.patch(_url(budget, planned), json={"version": 2, field: None})
        assert response.status_code == 422, field


def test_update_due_date_must_stay_in_the_period(client, make_budget, make_planned):
    budget = make_budget()
    planned = make_planned(budget["id"])

    response = client.patch(_url(budget, planned), json={"version": 1, "due_date": "2027-01-05"})

    assert response.status_code == 422


def test_paid_or_skipped_cannot_be_changed(client, make_budget, make_planned):
    budget = make_budget()
    paid, skipped = make_planned(budget["id"]), make_planned(budget["id"])
    client.post(_url(budget, paid, "pay"), json={"version": 1})
    client.post(_url(budget, skipped, "skip"), json={"version": 1})

    for item in (paid, skipped):
        response = client.patch(_url(budget, item), json={"version": 2, "amount": "1"})
        assert response.status_code == 409
        assert "already" in response.json()["detail"]


def test_delete_planned(client, make_budget, make_planned):
    budget = make_budget()
    planned = make_planned(budget["id"])

    assert client.delete(_url(budget, planned)).status_code == 204
    assert client.get(_url(budget)).json() == []
    assert client.delete(_url(budget, planned)).status_code == 404


def test_other_family_cannot_see_or_change_planned(client, make_budget, make_planned):
    budget = make_budget()
    planned = make_planned(budget["id"])

    assert client.get(_url(budget), headers=OTHER_FAMILY).status_code == 404
    assert client.post(_url(budget), headers=OTHER_FAMILY,
                       json={"description": "x", "amount": "1", "due_date": "2026-12-05"}
                       ).status_code == 404
    assert client.patch(_url(budget, planned), headers=OTHER_FAMILY,
                        json={"version": 1, "amount": "1"}).status_code == 404
    assert client.post(_url(budget, planned, "pay"), headers=OTHER_FAMILY,
                       json={"version": 1}).status_code == 404
    assert client.post(_url(budget, planned, "skip"), headers=OTHER_FAMILY,
                       json={"version": 1}).status_code == 404
    assert client.delete(_url(budget, planned), headers=OTHER_FAMILY).status_code == 404


def test_planned_from_another_budget_is_404(client, make_budget, make_planned):
    budget, other = make_budget(), make_budget()
    planned = make_planned(other["id"])

    assert client.patch(_url(budget, planned), json={"version": 1, "amount": "1"}).status_code == 404


def test_deleting_the_budget_deletes_its_planned_expenses(client, make_budget, make_planned):
    budget = make_budget()
    make_planned(budget["id"])

    assert client.delete(f"/budgets/{budget['id']}").status_code == 204
    assert client.get(_url(budget)).status_code == 404


# --- pay and skip ------------------------------------------------------------

def test_pay_creates_an_expense(client, make_budget, make_category, make_planned, published):
    budget = make_budget()
    food = make_category(budget["id"])
    planned = make_planned(budget["id"], description="Groceries", amount="120",
                           category_id=food["id"])

    response = client.post(_url(budget, planned, "pay"), headers=ALICE, json={"version": 1})

    assert response.status_code == 200
    result = response.json()
    expense = result["expense"]
    assert expense["amount"] == "120.00"
    assert expense["category_id"] == food["id"]
    assert expense["description"] == "Groceries"
    assert expense["user_id"] == ALICE_ID  # whoever paid it
    assert result["planned_expense"]["status"] == "paid"
    assert result["planned_expense"]["expense_id"] == expense["id"]
    assert result["planned_expense"]["version"] == 2
    assert result["next"] is None
    expenses = client.get(f"/budgets/{budget['id']}/expenses").json()
    assert [e["id"] for e in expenses] == [expense["id"]]
    assert [name for name, _ in published] == ["expense_added"]


def test_pay_with_actual_amount_and_time(client, make_budget, make_planned):
    budget = make_budget()
    planned = make_planned(budget["id"], amount="300")

    result = client.post(_url(budget, planned, "pay"), json={
        "version": 1, "amount": "315.40", "spent_at": "2026-12-04T10:00:00+02:00",
    }).json()

    assert result["expense"]["amount"] == "315.40"
    assert result["expense"]["spent_at"] == "2026-12-04T08:00:00Z"
    assert result["planned_expense"]["amount"] == "300.00"  # the plan itself is kept


def test_pay_can_trigger_limit_events(client, make_budget, make_planned, published):
    budget = make_budget(total_limit="1000")
    planned = make_planned(budget["id"], amount="850")

    client.post(_url(budget, planned, "pay"), json={"version": 1})

    assert [name for name, _ in published] == ["expense_added", "budget_limit_warning"]


def test_pay_twice_is_409_and_creates_one_expense(client, make_budget, make_planned):
    budget = make_budget()
    planned = make_planned(budget["id"])
    client.post(_url(budget, planned, "pay"), json={"version": 1})

    assert client.post(_url(budget, planned, "pay"), json={"version": 1}).status_code == 409
    assert client.post(_url(budget, planned, "pay"), json={"version": 2}).status_code == 409
    assert len(client.get(f"/budgets/{budget['id']}/expenses").json()) == 1


def test_concurrent_pay_one_wins(client, make_budget, make_planned, published):
    budget = make_budget()
    planned = make_planned(budget["id"])

    codes = at_once(*[
        lambda: client.post(_url(budget, planned, "pay"), json={"version": 1}).status_code
    ] * 5)

    assert sorted(codes) == [200, 409, 409, 409, 409]
    assert len(client.get(f"/budgets/{budget['id']}/expenses").json()) == 1
    assert [name for name, _ in published] == ["expense_added"]  # only for the saved one


def test_skip(client, make_budget, make_planned, published):
    budget = make_budget()
    planned = make_planned(budget["id"])

    result = client.post(_url(budget, planned, "skip"), json={"version": 1}).json()

    assert result["planned_expense"]["status"] == "skipped"
    assert result["expense"] is None
    assert client.get(f"/budgets/{budget['id']}/expenses").json() == []
    assert published == []


def test_deleting_the_expense_keeps_the_paid_planned_expense(client, make_budget, make_planned):
    budget = make_budget()
    planned = make_planned(budget["id"])
    expense = client.post(_url(budget, planned, "pay"), json={"version": 1}).json()["expense"]

    client.delete(f"/budgets/{budget['id']}/expenses/{expense['id']}")

    [item] = client.get(_url(budget)).json()
    assert item["status"] == "paid"
    assert item["expense_id"] is None


# --- monthly ------------------------------------------------------------------

@pytest.mark.parametrize("action", ["pay", "skip"])
def test_monthly_plans_the_next_month_within_the_period(client, make_budget, make_planned, action):
    budget = make_budget(period_start="2026-12-01", period_end="2027-02-28")  # a quarter
    planned = make_planned(budget["id"], due_date="2026-12-31", recurrence="monthly")

    first = client.post(_url(budget, planned, action), json={"version": 1}).json()["next"]
    assert first["due_date"] == "2027-01-31"
    assert (first["description"], first["amount"], first["status"]) == ("Rent", "300.00", "planned")

    second = client.post(_url(budget, first, action), json={"version": 1}).json()["next"]
    assert second["due_date"] == "2027-02-28"  # the 31st doesn't exist in February

    assert client.post(_url(budget, second, action), json={"version": 1}).json()["next"] is None


def test_one_time_planned_has_no_next(client, make_budget, make_planned):
    budget = make_budget(period_start="2026-12-01", period_end="2027-12-31")
    planned = make_planned(budget["id"])

    assert client.post(_url(budget, planned, "pay"), json={"version": 1}).json()["next"] is None


@pytest.mark.parametrize(("start", "months", "expected"), [
    (date(2026, 12, 5), 1, date(2027, 1, 5)),
    (date(2026, 1, 31), 1, date(2026, 2, 28)),
    (date(2028, 1, 31), 1, date(2028, 2, 29)),  # leap year
    (date(2026, 1, 31), 3, date(2026, 4, 30)),
    (date(2026, 11, 15), 14, date(2028, 1, 15)),
])
def test_add_months(start, months, expected):
    assert add_months(start, months) == expected


# --- carry-over ----------------------------------------------------------------

def test_carry_over_continues_monthly_expenses(client, make_budget, make_category, make_planned):
    december = make_budget(name="December")
    january = make_budget(name="January", period_start="2027-01-01", period_end="2027-01-31")
    dec_home = make_category(december["id"], name="Home")
    jan_home = make_category(january["id"], name="Home")
    rent = make_planned(december["id"], description="Rent", amount="300",
                        due_date="2026-12-05", recurrence="monthly", category_id=dec_home["id"])
    make_planned(december["id"], description="Internet", amount="20",
                 due_date="2026-12-31", recurrence="monthly")
    make_planned(december["id"], description="Gift", amount="50")  # one-time: not carried
    client.post(_url(december, rent, "pay"), json={"version": 1})  # paid ones are carried too

    response = client.post(_url(january, None, "carry-over"),
                           json={"from_budget_id": december["id"]})

    assert response.status_code == 201
    assert [(p["description"], p["amount"], p["due_date"], p["category_id"], p["recurrence"])
            for p in response.json()] == [
        ("Rent", "300.00", "2027-01-05", jan_home["id"], "monthly"),
        ("Internet", "20.00", "2027-01-31", None, "monthly"),
    ]
    assert all(p["status"] == "planned" for p in response.json())


def test_carry_over_takes_the_latest_row_of_each_monthly_expense(client, make_budget, make_planned):
    quarter = make_budget(period_start="2026-10-01", period_end="2026-12-31")
    april = make_budget(period_start="2027-04-01", period_end="2027-04-30")
    october = make_planned(quarter["id"], due_date="2026-10-10", recurrence="monthly", amount="300")
    november = client.post(_url(quarter, october, "pay"), json={"version": 1}).json()["next"]
    client.patch(_url(quarter, november), json={"version": 1, "amount": "310"})  # price went up

    [carried] = client.post(_url(april, None, "carry-over"),
                            json={"from_budget_id": quarter["id"]}).json()

    assert (carried["due_date"], carried["amount"]) == ("2027-04-10", "310.00")


def test_carry_over_is_safe_to_repeat(client, make_budget, make_planned):
    december = make_budget()
    january = make_budget(period_start="2027-01-01", period_end="2027-01-31")
    make_planned(december["id"], recurrence="monthly")
    body = {"from_budget_id": december["id"]}

    assert len(client.post(_url(january, None, "carry-over"), json=body).json()) == 1
    assert client.post(_url(january, None, "carry-over"), json=body).json() == []
    assert len(client.get(_url(january)).json()) == 1


def test_carry_over_needs_another_budget_of_the_same_family(client, make_budget):
    budget = make_budget()
    foreign = make_budget(headers=OTHER_FAMILY)

    same = client.post(_url(budget, None, "carry-over"), json={"from_budget_id": budget["id"]})
    other = client.post(_url(budget, None, "carry-over"), json={"from_budget_id": foreign["id"]})

    assert same.status_code == 422
    assert other.status_code == 404


# --- balance, report, audit ------------------------------------------------------

def test_balance_and_report_show_planned(client, make_budget, make_category, make_planned,
                                         make_expense):
    budget = make_budget(total_limit="1000")
    food = make_category(budget["id"], name="Food", limit_amount="500")
    make_expense(budget["id"], amount="100", category_id=food["id"])
    make_planned(budget["id"], amount="200", category_id=food["id"])
    make_planned(budget["id"], amount="50")
    skipped = make_planned(budget["id"], amount="999")
    paid = make_planned(budget["id"], amount="30", category_id=food["id"])
    client.post(_url(budget, skipped, "skip"), json={"version": 1})
    client.post(_url(budget, paid, "pay"), json={"version": 1})

    balance = client.get(f"/budgets/{budget['id']}/balance").json()
    report = client.get(f"/budgets/{budget['id']}/report").json()

    # Paid counts as spent, skipped doesn't count at all.
    assert (balance["spent"], balance["remaining"]) == ("130.00", "870.00")
    assert (balance["planned"], balance["remaining_after_planned"]) == ("250.00", "620.00")
    assert report["total"] == balance
    assert report["by_category"][0]["planned"] == "200.00"
    assert report["uncategorized_planned"] == "50.00"


def test_planned_changes_are_in_the_audit_log(client, make_budget, make_planned):
    budget = make_budget()
    planned = make_planned(budget["id"])
    client.patch(_url(budget, planned), headers=ALICE, json={"version": 1, "amount": "310"})
    expense = client.post(_url(budget, planned, "pay"), json={"version": 2}).json()["expense"]

    entries = client.get(f"/budgets/{budget['id']}/audit").json()

    assert [(e["action"], e["entity_type"], e["user_id"]) for e in entries[:4]] == [
        ("update", "planned_expense", USER),   # paid
        ("create", "expense", USER),
        ("update", "planned_expense", ALICE_ID),
        ("create", "planned_expense", USER),
    ]
    assert entries[0]["changes"] == {
        "status": {"old": "planned", "new": "paid"},
        "expense_id": {"old": None, "new": expense["id"]},
    }
    assert entries[2]["changes"] == {"amount": {"old": "300.00", "new": "310.00"}}
