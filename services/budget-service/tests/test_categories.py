from tests.helpers import OTHER_FAMILY


def test_create_category(client, make_budget):
    budget = make_budget()

    response = client.post(f"/budgets/{budget['id']}/categories",
                           json={"name": "Food", "limit_amount": 500})

    assert response.status_code == 201
    category = response.json()
    assert category["budget_id"] == budget["id"]
    assert category["limit_amount"] == "500.00"
    assert category["version"] == 1


def test_duplicate_name_in_same_budget_is_409(client, make_budget, make_category):
    budget = make_budget()
    make_category(budget["id"], name="Food")

    response = client.post(f"/budgets/{budget['id']}/categories",
                           json={"name": "Food", "limit_amount": "100"})

    assert response.status_code == 409


def test_same_name_in_another_budget_is_fine(make_budget, make_category):
    make_category(make_budget()["id"], name="Food")
    make_category(make_budget()["id"], name="Food")


def test_rename_to_taken_name_is_409(client, make_budget, make_category):
    budget = make_budget()
    make_category(budget["id"], name="Food")
    fun = make_category(budget["id"], name="Fun")

    response = client.patch(f"/budgets/{budget['id']}/categories/{fun['id']}",
                            json={"version": 1, "name": "Food"})

    assert response.status_code == 409


def test_update_category(client, make_budget, make_category):
    budget = make_budget()
    category = make_category(budget["id"], name="Food")
    url = f"/budgets/{budget['id']}/categories/{category['id']}"

    # Keeping its own name is not a duplicate.
    response = client.patch(url, json={"version": 1, "name": "Food", "limit_amount": "600"})

    assert response.status_code == 200
    assert response.json()["limit_amount"] == "600.00"
    assert response.json()["version"] == 2
    assert client.patch(url, json={"version": 1, "limit_amount": "700"}).status_code == 409


def test_delete_category_keeps_its_expenses(client, make_budget, make_category, make_expense):
    budget = make_budget()
    category = make_category(budget["id"])
    expense = make_expense(budget["id"], category_id=category["id"])

    response = client.delete(f"/budgets/{budget['id']}/categories/{category['id']}")

    assert response.status_code == 204
    expenses = client.get(f"/budgets/{budget['id']}/expenses").json()
    assert [(e["id"], e["category_id"]) for e in expenses] == [(expense["id"], None)]


def test_other_family_cannot_touch_categories(client, make_budget, make_category):
    budget = make_budget()
    category = make_category(budget["id"])
    url = f"/budgets/{budget['id']}/categories"

    assert client.post(url, json={"name": "X", "limit_amount": "1"},
                       headers=OTHER_FAMILY).status_code == 404
    assert client.patch(f"{url}/{category['id']}", json={"version": 1, "name": "X"},
                        headers=OTHER_FAMILY).status_code == 404
    assert client.delete(f"{url}/{category['id']}", headers=OTHER_FAMILY).status_code == 404


def test_category_must_belong_to_the_budget_in_the_url(client, make_budget, make_category):
    budget, other = make_budget(), make_budget()
    category = make_category(budget["id"])

    response = client.patch(f"/budgets/{other['id']}/categories/{category['id']}",
                            json={"version": 1, "name": "X"})

    assert response.status_code == 404
