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


# --- DELETE /users/me --------------------------------------------------------

def delete_me(client, person, password=PASSWORD):
    body = None if password is None else {"current_password": password}
    return client.request("DELETE", "/users/me", json=body, headers=person.h)


def count(table):
    with engine.connect() as conn:
        return conn.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()


def test_delete_account_without_a_family(client, signup, published):
    person = signup()
    assert delete_me(client, person).status_code == 204
    assert client.get("/users/me", headers=person.h).status_code == 401  # the old token is dead
    login = client.post("/auth/login", json={"email": person.email, "password": PASSWORD})
    assert login.status_code == 401
    assert count("users") == 0
    assert [n for n, _ in published] == ["user_created", "user_deleted"]
    assert str(published[-1][1]["user_id"]) == person.id


def test_the_email_can_be_registered_again_after_deletion(client, signup):
    person = signup()
    delete_me(client, person)
    again = client.post("/auth/register", json={
        "email": person.email, "password": PASSWORD, "full_name": "Again"})
    assert again.status_code == 201


def test_delete_needs_the_password(client, signup):
    person = signup()
    assert delete_me(client, person, password=None).status_code == 422
    assert delete_me(client, person, password="wrong password").status_code == 401
    assert count("users") == 1  # nothing was deleted
    assert client.get("/users/me", headers=person.h).status_code == 200


def test_oauth_only_account_is_deleted_without_a_password(client, signup):
    person = signup()
    with engine.begin() as conn:
        conn.execute(text("UPDATE users SET password_hash = NULL"))
    assert delete_me(client, person, password=None).status_code == 204
    assert count("users") == 0


def test_a_member_deleting_the_account_leaves_the_family(client, family, member, published):
    admin, _ = family
    assert delete_me(client, member).status_code == 204
    members = client.get("/families/me/members", headers=admin.h).json()
    assert [m["user_id"] for m in members] == [admin.id]
    assert [n for n, _ in published][-2:] == ["family_left", "user_deleted"]
    left = published[-2][1]
    assert str(left["user_id"]) == member.id and left["family_deleted"] is False


def test_the_only_admin_cannot_delete_while_others_remain(client, family, member, published):
    admin, _ = family
    before = len(published)
    assert delete_me(client, admin).status_code == 409
    assert count("users") == 2 and count("user_roles") == 2  # all or nothing
    assert len(published) == before  # no events for a refused request


def test_an_admin_can_delete_after_promoting_someone(client, family, member):
    admin, _ = family
    client.patch(f"/families/me/members/{member.id}", json={"role": "admin"}, headers=admin.h)
    assert delete_me(client, admin).status_code == 204
    me = client.get("/users/me", headers=member.h).json()
    assert me["role"] == "admin" and me["family_id"]  # the family lives on


def test_the_last_person_deleting_the_account_removes_the_family(client, signup, published):
    person = signup()
    person.use(client.post("/families", json={"name": "Solo"}, headers=person.h))
    assert delete_me(client, person).status_code == 204
    assert count("families") == 0 and count("user_roles") == 0 and count("users") == 0
    assert published[-2][0] == "family_left" and published[-2][1]["family_deleted"] is True


def test_delete_requires_a_token(client):
    assert client.request("DELETE", "/users/me").status_code == 401
