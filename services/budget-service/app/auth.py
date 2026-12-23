"""Who is making the request, taken from the JWT that user-service issues at login.

The token is checked here, without calling user-service: both services share
JWT_SECRET (HS256). Claims:
    sub        user_id
    family_id  missing if the user has no family yet
    role       "admin" | "member" (missing without a family)
    typ        "access"; user-service signs other tokens (OAuth state) with the same secret
    exp        expiry time

- 401: no token, or it is invalid or expired.
- 403: the token is fine, but the user has no family, and budgets belong to families.

The token is trusted until it expires: someone removed from a family keeps
access until then (user-service issues tokens for 60 minutes by default).
"""
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import settings
from app.errors import ForbiddenError, UnauthorizedError

ALGORITHM = "HS256"
ROLES = ("admin", "member")

# Adds the "Authorize" button to Swagger UI. auto_error=False: without a token
# FastAPI would answer 403, but 401 is the right status, so we raise it ourselves.
bearer = HTTPBearer(auto_error=False, description="access_token from user-service (POST /auth/login)")


@dataclass(frozen=True)
class CurrentUser:
    user_id: UUID
    family_id: UUID
    role: str  # "admin" | "member"; every member may change budgets, so it isn't checked yet


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> CurrentUser:
    if credentials is None:
        raise UnauthorizedError("Missing bearer token")
    try:
        claims = jwt.decode(
            credentials.credentials,
            settings.jwt_secret.get_secret_value(),
            algorithms=[ALGORITHM],  # never take the algorithm from the token itself
            options={"require": ["exp", "sub"]},
        )
        if claims.get("typ") != "access":
            raise ValueError("not an access token")
        user_id = UUID(str(claims["sub"]))
        family_id = UUID(str(claims["family_id"])) if claims.get("family_id") else None
        if family_id is not None and claims.get("role") not in ROLES:
            raise ValueError("unknown role")
    except (jwt.PyJWTError, ValueError):
        # The reason isn't told to the client: it would only help someone forging tokens.
        raise UnauthorizedError("Invalid or expired token") from None

    if family_id is None:
        raise ForbiddenError("Create or join a family first, then log in again")
    return CurrentUser(user_id=user_id, family_id=family_id, role=claims["role"])
