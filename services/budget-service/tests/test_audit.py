from tests.helpers import ALICE, ALICE_ID, MISSING_ID, OTHER_FAMILY, USER, at_once


def audit(client, budget_id, **params):
    response = client.get(f"/budgets/{budget_id}/audit", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def test_create_is_logged_with_all_fields(client, make_budget):
    budget = make_budget(name="Dec", total_limit="1000")

    [entry] = audit(client, budget["id"])

    assert entry["action"] == "create"
    assert entry["entity_type"] == "budget"
    assert entry["entity_id"] == budget["id"]
    assert entry["user_id"] == USER
    assert entry["changes"] == {
        "name": {"old": None, "new": "Dec"},
        "period_start": {"old": None, "new": "2026-12-01"},
        "period_end": {"old": None, "new": "2026-12-31"},
        "total_limit": {"old": None, "new": "1000.00"},
        "currency": {"old": None, "new": "UAH"},
    }


def test_update_logs_only_changed_fields(client, make_budget):
    budget = make_budget(name="Dec", total_limit="1000")

    client.patch(f"/budgets/{budget['id']}",
                 json={"version": 1, "name": "Dec", "total_limit": "1200"})

    latest = audit(client, budget["id"])[0]
    assert latest["action"] == "update"
    assert latest["changes"] == {"total_limit": {"old": "1000.00", "new": "1200.00"}}


def test_update_that_changes_nothing_is_not_logged(client, make_budget):
    budget = make_budget(name="Dec")

    client.patch(f"/budgets/{budget['id']}", json={"version": 1, "name": "Dec"})

    assert len(audit(client, budget["id"])) == 1


def test_failed_changes_are_not_logged(client, make_budget, make_category):
    budget = make_budget()
    make_category(budget["id"], name="Food")
    url = f"/budgets/{budget['id']}"

    assert client.patch(url, json={"version": 9, "name": "X"}).status_code == 409
    assert client.patch(url, json={"version": 1, "period_end": "2026-11-01"}).status_code == 422
    assert client.post(f"{url}/categories",
                       json={"name": "Food", "limit_amount": "1"}).status_code == 409

    assert [e["action"] for e in audit(client, budget["id"])] == ["create", "create"]


def test_expense_changes_are_logged_in_utc_with_the_author(client, make_budget, make_category,
                                                          make_expense):
    budget = make_budget()
    category = make_category(budget["id"])
    expense = make_expense(budget["id"], amount="450.5", category_id=category["id"],
                           spent_at="2026-12-10T16:30:00+02:00", headers=ALICE)

    created = audit(client, budget["id"])[0]
    assert created["user_id"] == ALICE_ID
    assert created["changes"]["amount"] == {"old": None, "new": "450.50"}
    assert created["changes"]["spent_at"] == {"old": None, "new": "2026-12-10T14:30:00+00:00"}

    # The same moment in another time zone is not a change.
    client.patch(f"/budgets/{budget['id']}/expenses/{expense['id']}", json={
        "version": 1, "spent_at": "2026-12-10T14:30:00Z", "category_id": None,
    })
    updated = audit(client, budget["id"])[0]
    assert updated["user_id"] == USER
    assert updated["changes"] == {"category_id": {"old": category["id"], "new": None}}


def test_concurrent_updates_log_one_change(client, make_budget, make_expense):
    budget = make_budget()
    expense = make_expense(budget["id"])
    url = f"/budgets/{budget['id']}/expenses/{expense['id']}"
    before = len(audit(client, budget["id"]))

    at_once(lambda: client.patch(url, json={"version": 1, "amount": "20"}),
            lambda: client.patch(url, json={"version": 1, "amount": "30"}))

    assert len(audit(client, budget["id"])) == before + 1


def test_newest_first_and_paging(client, make_budget, make_expense):
    budget = make_budget()
    for _ in range(4):
        make_expense(budget["id"])

    everything = audit(client, budget["id"])
    page = audit(client, budget["id"], limit=2, offset=1)

    ids = [e["id"] for e in everything]
    assert ids == sorted(ids, reverse=True)
    assert [e["id"] for e in page] == ids[1:3]


def test_history_survives_budget_deletion(client, make_budget, make_category, make_expense):
    budget = make_budget(name="Dec")
    category = make_category(budget["id"])
    expense = make_expense(budget["id"])
    client.delete(f"/budgets/{budget['id']}/expenses/{expense['id']}")
    client.delete(f"/budgets/{budget['id']}/categories/{category['id']}")
    client.delete(f"/budgets/{budget['id']}")

    entries = audit(client, budget["id"])

    assert [(e["action"], e["entity_type"]) for e in entries[:3]] == [
        ("delete", "budget"), ("delete", "category"), ("delete", "expense"),
    ]
    assert entries[0]["changes"]["name"] == {"old": "Dec", "new": None}
    assert audit(client, budget["id"], offset=100) == []


def test_other_family_gets_404_even_after_deletion(client, make_budget):
    budget = make_budget()
    url = f"/budgets/{budget['id']}/audit"

    assert client.get(url, headers=OTHER_FAMILY).status_code == 404
    client.delete(f"/budgets/{budget['id']}")
    assert client.get(url, headers=OTHER_FAMILY).status_code == 404


def test_unknown_budget_is_404(client):
    assert client.get(f"/budgets/{MISSING_ID}/audit").status_code == 404
