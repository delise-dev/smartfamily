from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import events
from app.dependencies import Principal
from app.errors import ConflictError, UnauthorizedError
from app.metrics import LOGINS, REGISTRATIONS
from app.models import User, UserRole
from app.oauth import OAuthProfile
from app.schemas import LoginRequest, PasswordChange, ProfileUpdate, RegisterRequest
from app.security import DUMMY_HASH, create_access_token, hash_password, verify_password

BAD_LOGIN = "Invalid email or password"


def _created(user: User) -> None:
    REGISTRATIONS.inc()
    # Only ids and the name travel in events: no email, no secrets.
    events.publish("user_created", {"user_id": user.id, "full_name": user.full_name})


def register(db: Session, data: RegisterRequest) -> User:
    email = data.email.lower()
    if db.scalar(select(User.id).where(User.email == email)):
        raise ConflictError("This email is already registered")
    user = User(email=email, full_name=data.full_name, password_hash=hash_password(data.password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:  # two registrations with one email at the same moment
        db.rollback()
        raise ConflictError("This email is already registered") from None
    _created(user)
    return user


def authenticate(db: Session, data: LoginRequest) -> User:
    user = db.scalar(select(User).where(User.email == data.email.lower()))
    stored = user.password_hash if user and user.password_hash else DUMMY_HASH
    ok = verify_password(data.password, stored)  # always runs: same time either way
    if not (user and user.password_hash and ok):
        LOGINS.labels("password", "failure").inc()
        raise UnauthorizedError(BAD_LOGIN)  # the same answer for "no user" and "bad password"
    LOGINS.labels("password", "success").inc()
    return user


def issue_token(db: Session, user: User) -> tuple[str, int]:
    """A token with the user's CURRENT family and role."""
    membership = db.get(UserRole, user.id)
    return create_access_token(
        user.id,
        membership.family_id if membership else None,
        membership.role if membership else None,
    )


def update_profile(db: Session, principal: Principal, data: ProfileUpdate) -> User:
    user = principal.user
    for field in data.model_fields_set:
        value = getattr(data, field)
        if value is None and field == "full_name":
            continue  # a name can't be cleared
        setattr(user, field, value)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ConflictError("This Telegram account is linked to another user") from None
    return user


def change_password(db: Session, principal: Principal, data: PasswordChange) -> None:
    user = principal.user
    if not user.password_hash:
        raise ConflictError("This account signs in with OAuth and has no password")
    if not verify_password(data.current_password, user.password_hash):
        raise UnauthorizedError("The current password is wrong")
    user.password_hash = hash_password(data.new_password)
    db.commit()


def oauth_login(db: Session, provider: str, profile: OAuthProfile) -> User:
    """Log in by provider identity, creating the account on first use.

    An existing account with the same email is NOT linked automatically: that
    would let anyone who controls an email at a weak provider take over the
    account. The user signs in with their password instead.
    """
    user = db.scalar(select(User).where(
        User.oauth_provider == provider, User.oauth_id == profile.oauth_id
    ))
    if user is None:
        if db.scalar(select(User.id).where(User.email == profile.email)):
            LOGINS.labels(provider, "failure").inc()
            raise ConflictError("This email is already registered: sign in with your password")
        user = User(email=profile.email, full_name=profile.full_name,
                    oauth_provider=provider, oauth_id=profile.oauth_id)
        db.add(user)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise ConflictError("This email is already registered") from None
        _created(user)
    LOGINS.labels(provider, "success").inc()
    return user
