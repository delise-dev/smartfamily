"""Who is making the request.

TEMPORARY STUB until stage 4 (JWT). The user and family are taken from the
optional headers X-User-Id and X-Family-Id, with fixed defaults, so the API can
be used from Swagger UI before user-service exists. Send a different
X-Family-Id to act as another family.

In stage 4 only get_current_user() changes: it will read the same data from the
JWT, and no router or service code has to be touched.
"""
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import Header

DEV_USER_ID = UUID("00000000-0000-0000-0000-000000000001")
DEV_FAMILY_ID = UUID("00000000-0000-0000-0000-0000000000f1")


@dataclass(frozen=True)
class CurrentUser:
    user_id: UUID
    family_id: UUID
    role: str  # "admin" | "member"


def get_current_user(
    x_user_id: Annotated[UUID, Header()] = DEV_USER_ID,
    x_family_id: Annotated[UUID, Header()] = DEV_FAMILY_ID,
) -> CurrentUser:
    return CurrentUser(user_id=x_user_id, family_id=x_family_id, role="admin")
