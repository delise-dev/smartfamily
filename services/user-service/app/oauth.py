"""OAuth 2.0 authorization code flow for Google and Facebook.

/auth/oauth/{provider} redirects the browser to the provider; the provider
sends the user back to /auth/oauth/{provider}/callback?code=...&state=...,
where we swap the code for the user's profile (fetch_profile) and log them in.
`state` is a signed, 10-minute value (see security.py) that protects against
forged callbacks. Real use needs client ids/secrets from the Google Cloud
console / Meta for Developers; without them the provider answers 501.
"""
import logging
from dataclasses import dataclass
from urllib.parse import urlencode

import httpx

from app.config import settings
from app.errors import BusinessRuleError

log = logging.getLogger(__name__)

PROVIDERS = {
    "google": {
        "authorize": "https://accounts.google.com/o/oauth2/v2/auth",
        "token": "https://oauth2.googleapis.com/token",
        "userinfo": "https://openidconnect.googleapis.com/v1/userinfo",
        "scope": "openid email profile",
    },
    "facebook": {
        "authorize": "https://www.facebook.com/v19.0/dialog/oauth",
        "token": "https://graph.facebook.com/v19.0/oauth/access_token",
        "userinfo": "https://graph.facebook.com/me?fields=id,name,email",
        "scope": "email,public_profile",
    },
}
TIMEOUT = 5.0


class OAuthError(Exception):
    """The provider failed or refused: answered with 502."""


@dataclass(frozen=True)
class OAuthProfile:
    oauth_id: str
    email: str
    full_name: str


def credentials(provider: str) -> tuple[str, str] | None:
    client_id = getattr(settings, f"{provider}_client_id")
    secret = getattr(settings, f"{provider}_client_secret")
    return (client_id, secret) if client_id and secret else None


def redirect_uri(provider: str) -> str:
    return f"{settings.oauth_redirect_base.rstrip('/')}/auth/oauth/{provider}/callback"


def authorize_url(provider: str, state: str) -> str:
    client_id, _ = credentials(provider)
    query = urlencode({
        "client_id": client_id,
        "redirect_uri": redirect_uri(provider),
        "response_type": "code",
        "scope": PROVIDERS[provider]["scope"],
        "state": state,
    })
    return f"{PROVIDERS[provider]['authorize']}?{query}"


def fetch_profile(provider: str, code: str) -> OAuthProfile:
    """Swap the code for the user's profile. Raises OAuthError / BusinessRuleError."""
    client_id, secret = credentials(provider)
    urls = PROVIDERS[provider]
    try:
        token = httpx.post(urls["token"], timeout=TIMEOUT, data={
            "grant_type": "authorization_code", "code": code,
            "client_id": client_id, "client_secret": secret,
            "redirect_uri": redirect_uri(provider),
        })
        token.raise_for_status()
        info = httpx.get(
            urls["userinfo"], timeout=TIMEOUT,
            headers={"Authorization": f"Bearer {token.json()['access_token']}"},
        )
        info.raise_for_status()
        data = info.json()
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        log.warning("OAuth %s failed: %r", provider, exc)
        raise OAuthError(f"{provider} did not accept the login") from None

    oauth_id = str(data.get("sub") or data.get("id") or "")
    email = (data.get("email") or "").strip().lower()
    if not oauth_id or not email:
        raise BusinessRuleError(f"{provider} did not give an email address")
    if provider == "google" and data.get("email_verified") is not True:
        raise BusinessRuleError("The Google email is not verified")
    return OAuthProfile(oauth_id=oauth_id, email=email, full_name=(data.get("name") or email)[:100])
