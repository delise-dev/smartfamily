"""Who is calling.

The token proves WHO the user is (`sub`). Their family and role are read from
the database on every request, not trusted from the token: if an admin removes
someone or changes a role, it takes effect at once here (the other services
trust the token until it expires, which is why it is short-lived).
"""
from dataclasses import dataclass
from typing import Annotated

import jwt
from fastapi import Depends, Header
from sqlalchemy.orm import Session

from app.database import get_db
from app.errors import ForbiddenError, UnauthorizedError
from app.models import User, UserRole
from app.security import decode_access_token

DbSession = Annotated[Session, Depends(get_db)]


@dataclass
class Principal:
    user: User
    membership: UserRole | None

    @property
    def family_id(self):
        return self.membership.family_id if self.membership else None


def get_principal(
    db: DbSession, authorization: Annotated[str | None, Header()] = None
) -> Principal:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise UnauthorizedError("Missing bearer token")
    try:
        claims = decode_access_token(authorization[7:].strip())
        user = db.get(User, claims["sub"])
    except (jwt.PyJWTError, ValueError):
        raise UnauthorizedError("Invalid or expired token") from None
    if user is None:  # the account was deleted after the token was issued
        raise UnauthorizedError("Invalid or expired token")
    return Principal(user=user, membership=db.get(UserRole, user.id))


CurrentUser = Annotated[Principal, Depends(get_principal)]


def get_member(principal: CurrentUser) -> Principal:
    if principal.membership is None:
        raise ForbiddenError("Create or join a family first")
    return principal


FamilyMember = Annotated[Principal, Depends(get_member)]


def get_admin(principal: FamilyMember) -> Principal:
    if principal.membership.role != "admin":
        raise ForbiddenError("Only a family admin can do this")
    return principal


FamilyAdmin = Annotated[Principal, Depends(get_admin)]
