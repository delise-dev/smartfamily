import httpx
import pytest

from app import oauth
from app.config import settings
from app.oauth import OAuthError, OAuthProfile
from app.security import create_oauth_state
from tests.conftest import PASSWORD

PROFILE = OAuthProfile(oauth_id="g-123", email="olena@example.com", full_name="Olena")


@pytest.fixture
def google(monkeypatch):
    monkeypatch.setattr(settings, "google_client_id", "client-id")
    monkeypatch.setattr(settings, "google_client_secret", "client-secret")


def callback(client, provider="google", state=None, code="abc"):
    state = state or create_oauth_state(provider)
    return client.get(f"/auth/oauth/{provider}/callback", params={"code": code, "state": state})


def test_unknown_provider_and_missing_configuration(client):
    assert client.get("/auth/oauth/github", follow_redirects=False).status_code == 404
    assert client.get("/auth/oauth/google", follow_redirects=False).status_code == 501


def test_start_redirects_to_the_provider(client, google):
    r = client.get("/auth/oauth/google", follow_redirects=False)
    assert r.status_code == 307
    location = r.headers["location"]
    assert location.startswith("https://accounts.google.com/")
    assert "client_id=client-id" in location and "state=" in location
    assert "client-secret" not in location


def test_callback_rejects_a_bad_state(client, google, monkeypatch):
    monkeypatch.setattr(oauth, "fetch_profile", lambda *_: PROFILE)
    assert callback(client, state="forged").status_code == 422
    assert callback(client, provider="google", state=create_oauth_state("facebook")).status_code == 422


def test_first_login_creates_the_account_second_reuses_it(client, google, monkeypatch, published):
    monkeypatch.setattr(oauth, "fetch_profile", lambda *_: PROFILE)
    first = callback(client)
    assert first.status_code == 200
    me = client.get("/users/me", headers={"Authorization": f"Bearer {first.json()['access_token']}"}).json()
    assert me["email"] == "olena@example.com" and me["oauth_provider"] == "google"
    second = callback(client)
    me2 = client.get("/users/me", headers={"Authorization": f"Bearer {second.json()['access_token']}"}).json()
    assert me2["id"] == me["id"]
    assert [n for n, _ in published] == ["user_created"]  # only once


def test_an_existing_email_is_not_taken_over(client, google, monkeypatch):
    client.post("/auth/register", json={"email": "olena@example.com", "password": PASSWORD, "full_name": "O"})
    monkeypatch.setattr(oauth, "fetch_profile", lambda *_: PROFILE)
    assert callback(client).status_code == 409


def test_provider_failure_is_a_bad_gateway(client, google, monkeypatch):
    def boom(*_):
        raise OAuthError("google did not accept the login")
    monkeypatch.setattr(oauth, "fetch_profile", boom)
    assert callback(client).status_code == 502


class FakeResponse:
    def __init__(self, data):
        self.data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self.data


def fake_provider(monkeypatch, userinfo):
    monkeypatch.setattr(httpx, "post", lambda *a, **k: FakeResponse({"access_token": "t"}))
    monkeypatch.setattr(httpx, "get", lambda *a, **k: FakeResponse(userinfo))


def test_fetch_profile_reads_google(google, monkeypatch):
    fake_provider(monkeypatch, {"sub": "1", "email": "A@B.com", "email_verified": True, "name": "A"})
    assert oauth.fetch_profile("google", "code") == OAuthProfile("1", "a@b.com", "A")


def test_fetch_profile_refuses_unverified_or_missing_email(google, monkeypatch):
    from app.errors import BusinessRuleError
    fake_provider(monkeypatch, {"sub": "1", "email": "a@b.com", "email_verified": False})
    with pytest.raises(BusinessRuleError):
        oauth.fetch_profile("google", "code")
    fake_provider(monkeypatch, {"sub": "1", "name": "No Email"})
    with pytest.raises(BusinessRuleError):
        oauth.fetch_profile("google", "code")


def test_fetch_profile_wraps_network_errors(google, monkeypatch):
    def down(*a, **k):
        raise httpx.ConnectError("down")
    monkeypatch.setattr(httpx, "post", down)
    with pytest.raises(OAuthError):
        oauth.fetch_profile("google", "code")
