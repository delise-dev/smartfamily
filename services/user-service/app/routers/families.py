from uuid import UUID

from fastapi import APIRouter, status

from app.dependencies import CurrentUser, DbSession, FamilyAdmin, FamilyMember
from app.schemas import (
    FamilyAccess, FamilyCreate, FamilyDetail, InviteCreated, JoinRequest, MemberRead, RoleChange,
)
from app.services import families as service
from app.services import users as users_service

router = APIRouter(prefix="/families", tags=["families"])


def _access(db, user, family, member) -> FamilyAccess:
    token, expires_in = users_service.issue_token(db, user)
    return FamilyAccess(access_token=token, expires_in=expires_in, family=family, role=member.role)


@router.post("", response_model=FamilyAccess, status_code=status.HTTP_201_CREATED)
def create_family(data: FamilyCreate, db: DbSession, principal: CurrentUser):
    """The creator becomes the admin. The answer has a new token that includes the family."""
    family, member = service.create_family(db, principal, data.name)
    return _access(db, principal.user, family, member)


@router.post("/join", response_model=FamilyAccess)
def join_family(data: JoinRequest, db: DbSession, principal: CurrentUser):
    """Join with an invite code from an admin (role: member)."""
    family, member = service.join_family(db, principal, data.code)
    return _access(db, principal.user, family, member)


@router.get("/me", response_model=FamilyDetail)
def my_family(db: DbSession, principal: FamilyMember):
    family = service.get_family(db, principal.family_id)
    return FamilyDetail(id=family.id, name=family.name, created_at=family.created_at,
                        members=service.list_members(db, family.id))


@router.get("/me/members", response_model=list[MemberRead])
def members(db: DbSession, principal: FamilyMember):
    return service.list_members(db, principal.family_id)


@router.post("/me/invites", response_model=InviteCreated, status_code=status.HTTP_201_CREATED)
def create_invite(db: DbSession, principal: FamilyAdmin):
    invite = service.create_invite(db, principal)
    return InviteCreated(code=invite.code, expires_at=invite.expires_at)


@router.patch("/me/members/{user_id}", response_model=MemberRead)
def change_role(user_id: UUID, data: RoleChange, db: DbSession, principal: FamilyAdmin):
    service.change_role(db, principal, user_id, data.role)
    return next(m for m in service.list_members(db, principal.family_id) if m.user_id == user_id)


@router.delete("/me/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_member(user_id: UUID, db: DbSession, principal: FamilyMember):
    """Admins remove anyone; any member can remove themselves (leave the family)."""
    service.remove_member(db, principal, user_id)


