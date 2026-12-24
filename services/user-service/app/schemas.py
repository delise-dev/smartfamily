import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

Name = Annotated[str, Field(min_length=1, max_length=100)]


def _check_password(value: str) -> str:
    # bcrypt only looks at the first 72 BYTES; refuse longer ones instead of cutting silently.
    if len(value.encode()) > 72:
        raise ValueError("password must be at most 72 bytes")
    return value


Password = Annotated[str, Field(min_length=8)]


class _Read(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class RegisterRequest(BaseModel):
    email: EmailStr
    password: Password
    full_name: Name

    _pw = field_validator("password")(_check_password)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int  # seconds


class UserRead(_Read):
    id: uuid.UUID
    email: str
    full_name: str
    oauth_provider: str | None
    telegram_id: int | None
    created_at: datetime


class ProfileRead(UserRead):
    """/users/me: the user plus their place in a family (null: no family yet)."""

    family_id: uuid.UUID | None = None
    role: Literal["admin", "member"] | None = None


class ProfileUpdate(BaseModel):
    """Only the fields that are sent are changed (`telegram_id: null` unlinks)."""

    full_name: Name | None = None
    telegram_id: int | None = Field(None, gt=0)


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=200)
    new_password: Password

    _pw = field_validator("new_password")(_check_password)


class AccountDelete(BaseModel):
    """Confirmation for DELETE /users/me. Needed for accounts that have a password;
    an account that signs in only with OAuth has none, so the body can be left out."""

    current_password: str | None = Field(None, max_length=200)


class FamilyCreate(BaseModel):
    name: Name


class FamilyRead(_Read):
    id: uuid.UUID
    name: str
    created_at: datetime


class FamilyAccess(TokenResponse):
    """Answer to create/join: the family and a NEW token that already contains it."""

    family: FamilyRead
    role: Literal["admin", "member"]


class MemberRead(BaseModel):
    user_id: uuid.UUID
    full_name: str
    email: str
    role: Literal["admin", "member"]
    joined_at: datetime


class FamilyDetail(FamilyRead):
    members: list[MemberRead]


class InviteCreated(BaseModel):
    code: str
    expires_at: datetime


class JoinRequest(BaseModel):
    code: str = Field(min_length=1, max_length=32)


class RoleChange(BaseModel):
    role: Literal["admin", "member"]
