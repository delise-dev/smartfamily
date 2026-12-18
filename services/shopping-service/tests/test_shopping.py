from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

SERVICE_DIR = Path(__file__).resolve().parent.parent
if str(SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(SERVICE_DIR))

import main  # noqa: E402
from database import Base, get_db  # noqa: E402

TEST_ENGINE = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=TEST_ENGINE)


@pytest.fixture()
def client(monkeypatch):
    Base.metadata.drop_all(bind=TEST_ENGINE)
    Base.metadata.create_all(bind=TEST_ENGINE)

    published_events = []

    def fake_publish(event_name, payload):
        published_events.append((event_name, payload))

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    monkeypatch.setattr(main.events, "publish_event", fake_publish)
    main.app.dependency_overrides[get_db] = override_get_db

    test_client = TestClient(main.app)
    test_client.published_events = published_events
    try:
        yield test_client
    finally:
        main.app.dependency_overrides.clear()


def test_health_check(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_create_list_and_add_item(client):
    list_res = client.post("/lists", json={"family_id": 1, "title": "Продукти"})
    assert list_res.status_code == 201
    list_id = list_res.json()["id"]

    item_res = client.post(
        f"/lists/{list_id}/items",
        json={"name": "Молоко", "quantity": 2, "price": 3.5},
    )
    assert item_res.status_code == 201
    assert item_res.json()["name"] == "Молоко"

    lists_res = client.get("/lists?family_id=1")
    assert lists_res.status_code == 200
    assert len(lists_res.json()[0]["items"]) == 1


def test_purchase_item_publishes_event(client):
    list_id = client.post("/lists", json={"family_id": 1, "title": "Покупки"}).json()["id"]
    item_id = client.post(
        f"/lists/{list_id}/items",
        json={"name": "Творог", "quantity": 3, "price": 1.75},
    ).json()["id"]

    patch_res = client.patch(f"/items/{item_id}", json={"is_purchased": True})
    assert patch_res.status_code == 200
    assert patch_res.json()["is_purchased"] is True
    assert patch_res.json()["purchased_at"] is not None

    assert len(client.published_events) == 1
    event_name, payload = client.published_events[0]
    assert event_name == "item_purchased"
    assert payload["name"] == "Творог"
    assert str(payload["total_amount"]) == "5.25"


def test_suggestions_filter_by_budget_and_active_items(client):
    list_id = client.post("/lists", json={"family_id": 1, "title": "Історія"}).json()["id"]
    milk_id = client.post(
        f"/lists/{list_id}/items",
        json={"name": "Молоко", "quantity": 1, "price": 3.5},
    ).json()["id"]
    bread_old_id = client.post(
        f"/lists/{list_id}/items",
        json={"name": "Хліб", "quantity": 1, "price": 2.0},
    ).json()["id"]
    # Некупленный дубликат "Хліб" должен исключить его из рекомендаций
    client.post(f"/lists/{list_id}/items", json={"name": "Хліб", "quantity": 1, "price": 2.0})

    client.patch(f"/items/{milk_id}", json={"is_purchased": True})
    client.patch(f"/items/{bread_old_id}", json={"is_purchased": True})

    res_all = client.get("/suggestions?family_id=1&max_price=5")
    assert res_all.status_code == 200
    names = [item["name"] for item in res_all.json()]
    assert names == ["Молоко"]

    res_tight = client.get("/suggestions?family_id=1&max_price=2")
    assert res_tight.status_code == 200
    assert res_tight.json() == []


def test_reminders_only_due(client):
    past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    future = (datetime.now(timezone.utc) + timedelta(hours=5)).isoformat()

    client.post("/lists", json={"family_id": 1, "title": "Терміново", "reminder_at": past})
    client.post("/lists", json={"family_id": 1, "title": "На потім", "reminder_at": future})

    res = client.get("/reminders?family_id=1&only_due=true")
    assert res.status_code == 200
    data = res.json()
    assert len(data) == 1
    assert data[0]["title"] == "Терміново"
    assert data[0]["is_overdue"] is True