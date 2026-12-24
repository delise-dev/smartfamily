import jwt

from app.config import settings
from app.database import engine
from sqlalchemy import text


def claims(person):
    return jwt.decode(person.token, settings.jwt_secret, algorithms=["HS256"])


def test_creator_becomes_admin_and_token_has_the_family(client, signup, published):
    person = signup()
    r = client.post("/families", json={"name": "Home"}, headers=person.h)
    assert r.status_code == 201 and r.json()["role"] == "admin"
    person.use(r)
    assert claims(person)["family_id"] == r.json()["family"]["id"] and claims(person)["role"] == "admin"
    assert [n for n, _ in published] == ["user_created", "family_created"]


def test_one_family_per_user(client, signup):
    person = signup()
    assert client.post("/families", json={"name": "A"}, headers=person.h).status_code == 201
    assert client.post("/families", json={"name": "B"}, headers=person.h).status_code == 409


def test_family_endpoints_need_a_family(client, signup):
    person = signup()
    assert client.get("/families/me", headers=person.h).status_code == 403
    assert client.post("/families/me/invites", headers=person.h).status_code == 403


def test_family_details_list_members(client, family, member):
    admin, _ = family
    body = client.get("/families/me", headers=admin.h).json()
    assert body["name"] == "Home"
    assert [(m["full_name"], m["role"]) for m in body["members"]] == [
        (admin.name, "admin"), (member.name, "member")]
    assert client.get("/families/me/members", headers=member.h).status_code == 200


def test_join_with_an_invite(client, signup, family, published):
    _, code = family
    person = signup()
    r = client.post("/families/join", json={"code": code}, headers=person.h)
    assert r.status_code == 200 and r.json()["role"] == "member"
    person.use(r)
    assert claims(person)["role"] == "member"
    assert published[-1][0] == "family_joined" and published[-1][1]["role"] == "member"


def test_an_invite_works_once(client, signup, family):
    _, code = family
    first, second = signup(), signup()
    assert client.post("/families/join", json={"code": code}, headers=first.h).status_code == 200
    assert client.post("/families/join", json={"code": code}, headers=second.h).status_code == 404


def test_expired_and_unknown_invites_look_the_same(client, signup, family):
    _, code = family
    with engine.begin() as conn:
        conn.execute(text("UPDATE family_invites SET expires_at = now() - interval '1 hour'"))
    person = signup()
    expired = client.post("/families/join", json={"code": code}, headers=person.h)
    unknown = client.post("/families/join", json={"code": "nope"}, headers=person.h)
    assert expired.status_code == unknown.status_code == 404
    assert expired.json() == unknown.json()


def test_cannot_join_twice(client, member, family):
    _, code = family
    assert client.post("/families/join", json={"code": code}, headers=member.h).status_code == 409


def test_only_admins_invite_and_manage(client, family, member):
    admin, _ = family
    assert client.post("/families/me/invites", headers=member.h).status_code == 403
    url = f"/families/me/members/{admin.id}"
    assert client.patch(url, json={"role": "member"}, headers=member.h).status_code == 403
    assert client.delete(url, headers=member.h).status_code == 403


def test_promote_and_demote(client, family, member):
    admin, _ = family
    url = f"/families/me/members/{member.id}"
    assert client.patch(url, json={"role": "admin"}, headers=admin.h).json()["role"] == "admin"
    # the new admin may demote the old one: there is still one admin left
    assert client.patch(f"/families/me/members/{admin.id}", json={"role": "member"},
                        headers=member.h).status_code == 200


def test_the_last_admin_cannot_be_demoted(client, family, member):
    admin, _ = family
    r = client.patch(f"/families/me/members/{admin.id}", json={"role": "member"}, headers=admin.h)
    assert r.status_code == 409


def test_role_change_applies_at_once_even_with_an_old_token(client, family, member):
    admin, _ = family
    client.patch(f"/families/me/members/{member.id}", json={"role": "admin"}, headers=admin.h)
    # member's token still says "member", but the database says "admin"
    assert claims(member)["role"] == "member"
    assert client.post("/families/me/invites", headers=member.h).status_code == 201
    # after a refresh the token says it too
    member.use(client.post("/auth/refresh", headers=member.h))
    assert claims(member)["role"] == "admin"


def test_admin_removes_a_member(client, family, member, published):
    admin, _ = family
    assert client.delete(f"/families/me/members/{member.id}", headers=admin.h).status_code == 204
    assert client.get("/families/me", headers=member.h).status_code == 403
    assert published[-1] == ("family_left", {
        "family_id": published[-1][1]["family_id"], "user_id": __import__("uuid").UUID(member.id),
        "family_deleted": False})


def test_member_can_leave_but_not_remove_others(client, family, member):
    admin, _ = family
    assert client.delete(f"/families/me/members/{admin.id}", headers=member.h).status_code == 403
    assert client.delete(f"/families/me/members/{member.id}", headers=member.h).status_code == 204


def test_the_only_admin_cannot_leave_while_others_remain(client, family, member):
    admin, _ = family
    assert client.delete(f"/families/me/members/{admin.id}", headers=admin.h).status_code == 409


def test_the_last_person_leaving_removes_the_family(client, signup, published):
    person = signup()
    person.use(client.post("/families", json={"name": "Solo"}, headers=person.h))
    assert client.delete(f"/families/me/members/{person.id}", headers=person.h).status_code == 204
    assert published[-1][1]["family_deleted"] is True
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM families")).scalar_one() == 0


def test_families_are_isolated(client, signup, family, member):
    admin, _ = family
    other = signup("Other")
    other.use(client.post("/families", json={"name": "Elsewhere"}, headers=other.h))
    # another family's admin can't see, promote or remove my member: it looks like "no such member"
    url = f"/families/me/members/{member.id}"
    assert client.patch(url, json={"role": "admin"}, headers=other.h).status_code == 404
    assert client.delete(url, headers=other.h).status_code == 404
    assert [m["user_id"] for m in client.get("/families/me/members", headers=other.h).json()] == [other.id]


def test_two_simultaneous_create_family_requests_give_409_not_500(client, signup):
    """The same user sends two POST /families at once: one wins, the other gets a clean 409."""
    import threading
    from uuid import UUID

    from app.database import SessionLocal
    from app.dependencies import Principal
    from app.errors import ConflictError
    from app.models import User, UserRole
    from app.services import families

    person = signup()
    barrier, outcomes = threading.Barrier(2), []

    def attempt(n):
        with SessionLocal() as db:
            user = db.get(User, UUID(person.id))
            principal = Principal(user=user, membership=db.get(UserRole, user.id))
            barrier.wait()  # both have seen "no family yet" before either one saves
            try:
                families.create_family(db, principal, f"Family {n}")
                outcomes.append("created")
            except ConflictError:
                outcomes.append("conflict")

    threads = [threading.Thread(target=attempt, args=(n,)) for n in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]

    assert sorted(outcomes) == ["conflict", "created"]
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM families")).scalar_one() == 1
        assert conn.execute(text("SELECT count(*) FROM user_roles")).scalar_one() == 1
