from fastapi import APIRouter, status

from app.dependencies import CurrentUser, DbSession
from app.schemas import PasswordChange, ProfileRead, ProfileUpdate
from app.services import users as service

router = APIRouter(prefix="/users", tags=["users"])


def _profile(principal) -> ProfileRead:
    data = ProfileRead.model_validate(principal.user)
    if principal.membership:
        data.family_id, data.role = principal.membership.family_id, principal.membership.role
    return data


@router.get("/me", response_model=ProfileRead)
def get_me(principal: CurrentUser):
    return _profile(principal)


@router.patch("/me", response_model=ProfileRead)
def update_me(data: ProfileUpdate, db: DbSession, principal: CurrentUser):
    service.update_profile(db, principal, data)
    return _profile(principal)


@router.post("/me/password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(data: PasswordChange, db: DbSession, principal: CurrentUser):
    service.change_password(db, principal, data)
