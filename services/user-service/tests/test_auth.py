import time

import jwt
from sqlalchemy import text

from app.config import settings
from app.database import engine
from app.security import create_oauth_state
from tests.conftest import PASSWORD


def reg(client, **fields):
    body = {"email": "Anna@Example.com", "password": PASSWORD, "full_name": "Anna"} | fields
    return client.post("/auth/register", json=body)


def test_register_returns_profile_without_secrets(client):
    r = reg(client)
    assert r.status_code == 201
    body = r.json()
    assert body["email"] == "anna@example.com"  # lower-cased
    assert "password" not in body and "password_hash" not in body


def test_password_is_stored_as_bcrypt_hash(client):
    reg(client)
    with engine.connect() as conn:
        stored = conn.execute(text("SELECT password_hash FROM users")).scalar_one()
    assert stored.startswith("$2") and PASSWORD not in stored


def test_duplicate_email_in_any_case_is_a_conflict(client):
    assert reg(client).status_code == 201
    assert reg(client, email="anna@EXAMPLE.com").status_code == 409


def test_registration_validation(client):
    assert reg(client, email="not-an-email").status_code == 422
    assert reg(client, password="short").status_code == 422
    assert reg(client, password="x" * 73).status_code == 422  # bcrypt would cut it silently
    assert reg(client, password="ї" * 40).status_code == 422  # 80 bytes
    assert reg(client, full_name="").status_code == 422


def test_user_created_event_has_no_email(client, published):
    reg(client)
    assert [n for n, _ in published] == ["user_created"]
    assert set(published[0][1]) == {"user_id", "full_name"}


def test_login_gives_a_token_without_family(client):
    reg(client)
    r = client.post("/auth/login", json={"email": "ANNA@example.com", "password": PASSWORD})
    assert r.status_code == 200 and r.json()["token_type"] == "bearer"
    claims = jwt.decode(r.json()["access_token"], settings.jwt_secret, algorithms=["HS256"])
    assert set(claims) == {"sub", "iat", "exp", "typ"}  # no family yet
    assert claims["exp"] - claims["iat"] == r.json()["expires_in"]


def test_wrong_password_and_unknown_email_look_the_same(client):
    reg(client)
    bad = client.post("/auth/login", json={"email": "anna@example.com", "password": "nope-nope-nope"})
    unknown = client.post("/auth/login", json={"email": "who@example.com", "password": PASSWORD})
    assert bad.status_code == unknown.status_code == 401
    assert bad.json() == unknown.json()


def test_protected_endpoints_need_a_valid_token(client, signup):
    person = signup()
    assert client.get("/users/me").status_code == 401
    assert client.get("/users/me", headers={"Authorization": "Bearer junk"}).status_code == 401
    now = int(time.time())
    expired = jwt.encode({"sub": person.id, "exp": now - 5}, settings.jwt_secret, algorithm="HS256")
    forged = jwt.encode({"sub": person.id, "exp": now + 99}, "x" * 40, algorithm="HS256")
    no_exp = jwt.encode({"sub": person.id}, settings.jwt_secret, algorithm="HS256")
    for token in (expired, forged, no_exp):
        assert client.get("/users/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401
    assert client.get("/users/me", headers=person.h).status_code == 200


def test_oauth_state_is_not_an_access_token(client, signup):
    person = signup()
    state = create_oauth_state("google")
    forged = jwt.decode(state, settings.jwt_secret, algorithms=["HS256"]) | {"sub": person.id}
    token = jwt.encode(forged, settings.jwt_secret, algorithm="HS256")
    assert client.get("/users/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_token_of_a_deleted_user_is_rejected(client, signup):
    person = signup()
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM users"))
    assert client.get("/users/me", headers=person.h).status_code == 401


def test_refresh_picks_up_the_new_family(client, signup):
    person = signup()
    r = client.post("/auth/refresh", headers=person.h)
    assert "family_id" not in jwt.decode(r.json()["access_token"], settings.jwt_secret, algorithms=["HS256"])
    client.post("/families", json={"name": "Home"}, headers=person.h)
    r = client.post("/auth/refresh", headers=person.h)
    claims = jwt.decode(r.json()["access_token"], settings.jwt_secret, algorithms=["HS256"])
    assert claims["role"] == "admin" and claims["family_id"]


def test_swagger_has_the_authorize_button(client):
    """Swagger UI ignores a plain `Authorization` header field, so the API must
    declare bearer auth, otherwise protected endpoints can't be tried there."""
    schema = client.get("/openapi.json").json()
    assert schema["components"]["securitySchemes"]["HTTPBearer"]["scheme"] == "bearer"
    assert schema["paths"]["/families"]["post"]["security"] == [{"HTTPBearer": []}]
