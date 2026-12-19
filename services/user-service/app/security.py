"""Passwords and tokens.

* Passwords: bcrypt with a per-password salt. Only the hash is stored.
* Access tokens: JWT (HS256) with the claims the other services expect:
  `sub` = user_id, `family_id`, `role` (admin | member), `iat`, `exp`.
  A user without a family gets a token without `family_id`/`role`; the other
  services reject it, which is right: they only work with a family.
* OAuth `state`: a short-lived JWT of another type, so it can't be used as an
  access token (and the other way round).
"""
import time
from uuid import UUID

import bcrypt
import jwt

from app.config import settings

STATE_TTL_SECONDS = 600


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(settings.bcrypt_rounds)).decode()


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), password_hash.encode())
    except ValueError:  # a malformed hash must not crash the login
        return False


# Checked when the email is unknown, so "no such user" and "wrong password"
# take the same time and can't be told apart.
DUMMY_HASH = hash_password("dummy-password-for-timing")


def create_access_token(user_id: UUID, family_id: UUID | None, role: str | None) -> tuple[str, int]:
    now = int(time.time())
    expires_in = settings.jwt_expire_minutes * 60
    claims = {"sub": str(user_id), "iat": now, "exp": now + expires_in, "typ": "access"}
    if family_id is not None:
        claims |= {"family_id": str(family_id), "role": role}
    return jwt.encode(claims, settings.jwt_secret, algorithm=settings.jwt_algorithm), expires_in


def decode_access_token(token: str) -> dict:
    claims = jwt.decode(
        token,
        settings.jwt_secret,
        algorithms=[settings.jwt_algorithm],
        options={"require": ["exp", "sub"]},
    )
    if claims.get("typ", "access") != "access":
        raise jwt.InvalidTokenError("not an access token")
    return claims


def create_oauth_state(provider: str) -> str:
    claims = {"typ": "oauth_state", "provider": provider, "exp": int(time.time()) + STATE_TTL_SECONDS}
    return jwt.encode(claims, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def check_oauth_state(state: str, provider: str) -> bool:
    try:
        claims = jwt.decode(state, settings.jwt_secret, algorithms=[settings.jwt_algorithm],
                            options={"require": ["exp"]})
    except jwt.PyJWTError:
        return False
    return claims.get("typ") == "oauth_state" and claims.get("provider") == provider
