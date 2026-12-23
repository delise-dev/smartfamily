"""Who is making the request, taken from the JWT that user-service issues at login.

The token is checked here, without calling user-service: both services share
JWT_SECRET (HS256). Claims:
    sub        user_id
    family_id  missing if the user has no family yet
    role       "admin" | "member" (missing without a family)
    typ        "access"; user-service signs other tokens (OAuth state) with the same secret
    iat        when it was issued
    exp        expiry time

- 401: no token, or it is invalid or expired, or it was issued before the user
  left this family.
- 403: the token is fine, but the user has no family, and budgets belong to families.

Leaving a family: a token says which family it is for, and it stays valid for 60
minutes. So that a member who left (or was removed) can't keep using it, user-service
announces `family_left`; app/consumer.py records it in `family_departures`, and a token
for that family issued at or before the departure is rejected here. After rejoining,
the member gets a newer token, which works. The gap left is the moment between leaving
and the event arriving (normally well under a second; longer only if RabbitMQ is down).
"""
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.errors import ForbiddenError, UnauthorizedError
from app.models import FamilyDeparture

LEFT_FAMILY_DETAIL = "You are no longer a member of this family. Log in again."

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
    db: Annotated[Session, Depends(get_db)],  # the same session the endpoint gets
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

    left_at = db.scalar(select(FamilyDeparture.left_at).where(
        FamilyDeparture.user_id == user_id, FamilyDeparture.family_id == family_id,
    ))
    if left_at is not None:
        issued_at = claims.get("iat")
        # iat is in whole seconds, so a token from the same second as the departure counts
        # as older. Without iat we can't tell, so the token is refused too.
        if not isinstance(issued_at, int | float) or issued_at <= left_at.timestamp():
            raise UnauthorizedError(LEFT_FAMILY_DETAIL)
    return CurrentUser(user_id=user_id, family_id=family_id, role=claims["role"])
