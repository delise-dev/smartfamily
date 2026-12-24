import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import events
from app.config import settings
from app.dependencies import Principal
from app.errors import ConflictError, ForbiddenError, NotFoundError
from app.metrics import FAMILIES_CREATED, FAMILY_JOINS
from app.models import Family, FamilyInvite, User, UserRole
from app.schemas import MemberRead


def create_family(db: Session, principal: Principal, name: str) -> tuple[Family, UserRole]:
    if principal.membership is not None:
        raise ConflictError("You are already in a family: leave it first")
    family = Family(name=name)
    db.add(family)
    db.flush()
    member = UserRole(user_id=principal.user.id, family_id=family.id, role="admin")
    db.add(member)
    try:
        db.commit()
    except IntegrityError:
        # Two requests of the same user passed the check above at the same moment:
        # user_roles.user_id is the primary key, so only one of them can win.
        db.rollback()
        raise ConflictError("You are already in a family: leave it first") from None
    FAMILIES_CREATED.inc()
    events.publish("family_created", {
        "family_id": family.id, "name": family.name, "created_by": principal.user.id,
    })
    return family, member


def get_family(db: Session, family_id: UUID) -> Family:
    return db.get(Family, family_id)


def list_members(db: Session, family_id: UUID) -> list[MemberRead]:
    rows = db.execute(
        select(UserRole, User).join(User, User.id == UserRole.user_id)
        .where(UserRole.family_id == family_id).order_by(UserRole.joined_at)
    )
    return [MemberRead(user_id=u.id, full_name=u.full_name, email=u.email,
                       role=m.role, joined_at=m.joined_at) for m, u in rows]


def create_invite(db: Session, principal: Principal) -> FamilyInvite:
    invite = FamilyInvite(
        code=secrets.token_urlsafe(9),  # 72 random bits: can't be guessed
        family_id=principal.family_id,
        created_by=principal.user.id,
        expires_at=datetime.now(UTC) + timedelta(hours=settings.invite_ttl_hours),
    )
    db.add(invite)
    db.commit()
    return invite


def join_family(db: Session, principal: Principal, code: str) -> tuple[Family, UserRole]:
    if principal.membership is not None:
        raise ConflictError("You are already in a family: leave it first")
    # Locked, so one invite can't be used by two people at the same moment.
    invite = db.scalar(select(FamilyInvite).where(FamilyInvite.code == code).with_for_update())
    if invite is None or invite.used_by is not None or invite.expires_at < datetime.now(UTC):
        raise NotFoundError("Invite")  # unknown, used and expired look the same
    invite.used_by, invite.used_at = principal.user.id, datetime.now(UTC)
    member = UserRole(user_id=principal.user.id, family_id=invite.family_id, role="member")
    db.add(member)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ConflictError("You are already in a family") from None
    FAMILY_JOINS.inc()
    events.publish("family_joined", {
        "family_id": invite.family_id, "user_id": principal.user.id, "role": "member",
    })
    return db.get(Family, invite.family_id), member


def _target(db: Session, principal: Principal, user_id: UUID) -> UserRole:
    target = db.get(UserRole, user_id)
    if target is None or target.family_id != principal.family_id:
        raise NotFoundError("Member")  # another family's user looks like "no such member"
    return target


def _admin_count(db: Session, family_id: UUID) -> int:
    return db.scalar(select(func.count()).select_from(UserRole).where(
        UserRole.family_id == family_id, UserRole.role == "admin"))


def change_role(db: Session, principal: Principal, user_id: UUID, role: str) -> UserRole:
    target = _target(db, principal, user_id)
    if target.role == "admin" and role == "member" and _admin_count(db, target.family_id) == 1:
        raise ConflictError("A family needs at least one admin: promote someone else first")
    target.role = role
    db.commit()
    return target


def detach_member(db: Session, target: UserRole, blocked: str) -> bool:
    """Take a member out of the family, inside the caller's transaction (no commit).

    Returns True if the family went with them (they were the last member).
    `blocked` is the message when the only admin would leave others without an admin.
    """
    family_id = target.family_id
    members = db.scalar(select(func.count()).select_from(UserRole).where(
        UserRole.family_id == family_id))
    if target.role == "admin" and members > 1 and _admin_count(db, family_id) == 1:
        raise ConflictError(blocked)
    family_deleted = members == 1  # the last person leaves: the family disappears
    db.delete(target)
    db.flush()  # the membership row goes first, whatever else is deleted after it
    if family_deleted:
        db.delete(db.get(Family, family_id))
    return family_deleted


def announce_left(family_id: UUID, user_id: UUID, family_deleted: bool) -> None:
    events.publish("family_left", {
        "family_id": family_id, "user_id": user_id, "family_deleted": family_deleted,
    })


def remove_member(db: Session, principal: Principal, user_id: UUID) -> None:
    """An admin removes anyone; anyone can remove themselves (leave)."""
    if user_id != principal.user.id and principal.membership.role != "admin":
        raise ForbiddenError("Only a family admin can remove other members")
    target = _target(db, principal, user_id)
    family_id = target.family_id
    family_deleted = detach_member(
        db, target, "The only admin can't leave: promote someone else first")
    db.commit()
    announce_left(family_id, user_id, family_deleted)
