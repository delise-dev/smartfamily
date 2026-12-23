"""JWT checks. The tokens are made by tests/helpers.py in user-service's format."""
import time
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import Settings
from main import app
from tests.helpers import ALICE, ALICE_ID, FAMILY, OTHER_FAMILY, USER, auth, make_token

PUBLIC = {"/health"}


@pytest.fixture
def anonymous():
    """A client that sends no token."""
    with TestClient(app) as c:
        yield c


def test_user_and_family_come_from_the_token(client, make_budget):
    budget = make_budget(headers=ALICE)

    assert budget["created_by"] == ALICE_ID
    assert budget["family_id"] == FAMILY
    # Same family: visible to the default user too. Another family: not.
    assert client.get(f"/budgets/{budget['id']}").status_code == 200
    assert client.get(f"/budgets/{budget['id']}", headers=OTHER_FAMILY).status_code == 404


def test_old_stub_headers_are_ignored(client, make_budget):
    other = "00000000-0000-0000-0000-0000000000f2"
    budget = make_budget(headers={"X-User-Id": ALICE_ID, "X-Family-Id": other})

    assert (budget["created_by"], budget["family_id"]) == (USER, FAMILY)


def test_every_endpoint_needs_a_token(anonymous):
    """Goes through the whole API, so a new endpoint without auth fails here."""
    paths = anonymous.get("/openapi.json").json()["paths"]
    checked = 0
    for path, methods in paths.items():
        if path in PUBLIC:
            continue
        url = path
        for name in ("budget_id", "category_id", "expense_id", "planned_id"):
            url = url.replace("{" + name + "}", str(UUID(int=0)))
        assert "{" not in url, f"unknown path parameter in {path}"
        for method in methods:
            response = anonymous.request(method.upper(), url)
            assert response.status_code == 401, f"{method} {path}"
            assert response.headers["WWW-Authenticate"] == "Bearer"
            checked += 1
    assert checked >= 20


def test_health_and_metrics_are_public(anonymous):
    assert anonymous.get("/health").status_code == 200
    assert anonymous.get("/metrics").status_code == 200


@pytest.mark.parametrize("token", [
    pytest.param(lambda: "not-a-jwt", id="garbage"),
    pytest.param(lambda: make_token(secret="another-secret-that-is-long-enough-01234567"), id="wrong secret"),
    pytest.param(lambda: make_token(secret="", algorithm="none"), id="unsigned"),
    pytest.param(lambda: make_token(algorithm="HS512"), id="other algorithm"),
    pytest.param(lambda: make_token(exp=int(time.time()) - 1), id="expired"),
    pytest.param(lambda: make_token(exp=None), id="no expiry"),
    pytest.param(lambda: make_token(sub=None), id="no user"),
    pytest.param(lambda: make_token(sub="42"), id="user is not a UUID"),
    pytest.param(lambda: make_token(family_id="1"), id="family is not a UUID"),
    pytest.param(lambda: make_token(role="owner"), id="unknown role"),
    pytest.param(lambda: make_token(role=None), id="no role"),
    pytest.param(lambda: make_token(typ="oauth_state"), id="not an access token"),
    pytest.param(lambda: make_token(typ=None), id="no type"),
])
def test_invalid_token_is_401(client, token):
    response = client.get("/budgets", headers={"Authorization": f"Bearer {token()}"})

    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid or expired token"}


def test_other_auth_scheme_is_401(client):
    assert client.get("/budgets", headers={"Authorization": "Basic dTpw"}).status_code == 401


def test_user_without_a_family_is_403(client):
    response = client.get("/budgets", headers=auth(family_id=None, role=None))

    assert response.status_code == 403
    assert "family" in response.json()["detail"]


@pytest.mark.parametrize("secret", ["", "too-short"])
def test_service_refuses_a_weak_secret(monkeypatch, secret):
    monkeypatch.setenv("JWT_SECRET", secret)

    with pytest.raises(ValidationError) as error:
        Settings()

    assert "jwt_secret" in str(error.value)
    assert "too-short" not in str(error.value)  # the value itself isn't printed
