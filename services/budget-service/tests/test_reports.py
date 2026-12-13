from decimal import Decimal

from tests.helpers import ALICE, ALICE_ID, OTHER_FAMILY, USER


def test_balance_of_empty_budget(client, make_budget):
    budget = make_budget(total_limit="1000")

    response = client.get(f"/budgets/{budget['id']}/balance")

    assert response.status_code == 200
    assert response.json() == {
        "budget_id": budget["id"],
        "currency": "UAH",
        "total_limit": "1000.00",
        "spent": "0.00",
        "remaining": "1000.00",
        "used_percent": 0.0,
        "planned": "0.00",
        "remaining_after_planned": "1000.00",
    }


def test_balance_sums_expenses(client, make_budget, make_expense):
    budget = make_budget(total_limit="1000")
    make_expense(budget["id"], amount="450.50")
    make_expense(budget["id"], amount="0.10")

    balance = client.get(f"/budgets/{budget['id']}/balance").json()

    assert balance["spent"] == "450.60"
    assert balance["remaining"] == "549.40"
    assert balance["used_percent"] == 45.1


def test_balance_over_the_limit_goes_negative(client, make_budget, make_expense):
    budget = make_budget(total_limit="100")
    make_expense(budget["id"], amount="130")

    balance = client.get(f"/budgets/{budget['id']}/balance").json()

    assert balance["remaining"] == "-30.00"
    assert balance["used_percent"] == 130.0


def test_report(client, make_budget, make_category, make_expense):
    budget = make_budget(total_limit="1000")
    transport = make_category(budget["id"], name="Transport", limit_amount="100")
    food = make_category(budget["id"], name="Food", limit_amount="500")
    unused = make_category(budget["id"], name="Unused", limit_amount="50")
    make_expense(budget["id"], amount="300", category_id=food["id"])
    make_expense(budget["id"], amount="120", category_id=transport["id"], headers=ALICE)
    make_expense(budget["id"], amount="80")  # no category

    report = client.get(f"/budgets/{budget['id']}/report").json()

    assert report["total"]["spent"] == "500.00"
    assert report["by_category"] == [
        {"category_id": food["id"], "name": "Food", "limit_amount": "500.00",
         "spent": "300.00", "remaining": "200.00", "used_percent": 60.0, "planned": "0.00"},
        {"category_id": transport["id"], "name": "Transport", "limit_amount": "100.00",
         "spent": "120.00", "remaining": "-20.00", "used_percent": 120.0, "planned": "0.00"},
        {"category_id": unused["id"], "name": "Unused", "limit_amount": "50.00",
         "spent": "0.00", "remaining": "50.00", "used_percent": 0.0, "planned": "0.00"},
    ]
    assert report["uncategorized_spent"] == "80.00"
    # Categories plus uncategorized add up to the total.
    parts = [Decimal(c["spent"]) for c in report["by_category"]] + [Decimal("80.00")]
    assert sum(parts) == Decimal(report["total"]["spent"])
    assert report["by_member"] == [
        {"user_id": USER, "spent": "380.00", "expense_count": 2, "share_percent": 76.0},
        {"user_id": ALICE_ID, "spent": "120.00", "expense_count": 1, "share_percent": 24.0},
    ]


def test_other_family_cannot_see_balance_or_report(client, make_budget):
    budget = make_budget()

    assert client.get(f"/budgets/{budget['id']}/balance", headers=OTHER_FAMILY).status_code == 404
    assert client.get(f"/budgets/{budget['id']}/report", headers=OTHER_FAMILY).status_code == 404
