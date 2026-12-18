from sqlalchemy import text

from app.database import engine
from tests.conftest import PASSWORD


def test_me_shows_profile_and_family(client, signup):
    person = signup("Ira")
    me = client.get("/users/me", headers=person.h).json()
    assert me["full_name"] == "Ira 1" and me["family_id"] is None and me["role"] is None
    client.post("/families", json={"name": "Home"}, headers=person.h)
    me = client.get("/users/me", headers=person.h).json()
    assert me["role"] == "admin" and me["family_id"]


def test_update_profile(client, signup):
    person = signup()
    r = client.patch("/users/me", json={"full_name": "New Name", "telegram_id": 123456}, headers=person.h)
    assert r.status_code == 200
    assert (r.json()["full_name"], r.json()["telegram_id"]) == ("New Name", 123456)
    r = client.patch("/users/me", json={"telegram_id": None}, headers=person.h)  # unlink
    assert r.json()["telegram_id"] is None and r.json()["full_name"] == "New Name"


def test_cannot_change_email_or_id_through_the_profile(client, signup):
    person = signup()
    r = client.patch("/users/me", json={"email": "hacker@example.com", "id": "x"}, headers=person.h)
    assert r.status_code == 200 and r.json()["email"] == person.email and r.json()["id"] == person.id


def test_telegram_account_belongs_to_one_user(client, signup):
    a, b = signup(), signup()
    assert client.patch("/users/me", json={"telegram_id": 42}, headers=a.h).status_code == 200
    assert client.patch("/users/me", json={"telegram_id": 42}, headers=b.h).status_code == 409


def test_change_password(client, signup):
    person = signup()
    body = {"current_password": PASSWORD, "new_password": "a brand new password"}
    assert client.post("/users/me/password", json=body, headers=person.h).status_code == 204
    old = client.post("/auth/login", json={"email": person.email, "password": PASSWORD})
    new = client.post("/auth/login", json={"email": person.email, "password": "a brand new password"})
    assert (old.status_code, new.status_code) == (401, 200)


def test_change_password_needs_the_current_one(client, signup):
    person = signup()
    body = {"current_password": "wrong password", "new_password": "a brand new password"}
    assert client.post("/users/me/password", json=body, headers=person.h).status_code == 401
    weak = {"current_password": PASSWORD, "new_password": "short"}
    assert client.post("/users/me/password", json=weak, headers=person.h).status_code == 422


def test_oauth_only_account_has_no_password_to_change_or_log_in_with(client, signup):
    person = signup()
    with engine.begin() as conn:
        conn.execute(text("UPDATE users SET password_hash = NULL"))
    body = {"current_password": PASSWORD, "new_password": "a brand new password"}
    assert client.post("/users/me/password", json=body, headers=person.h).status_code == 409
    assert client.post("/auth/login", json={"email": person.email, "password": PASSWORD}).status_code == 401
