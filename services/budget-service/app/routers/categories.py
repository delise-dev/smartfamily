from uuid import UUID

from fastapi import APIRouter, status

from app.dependencies import DbSession, User
from app.schemas import CategoryCreate, CategoryRead, CategoryUpdate
from app.services import categories as service

router = APIRouter(prefix="/budgets/{budget_id}/categories", tags=["categories"])


@router.post("", response_model=CategoryRead, status_code=status.HTTP_201_CREATED)
def create_category(budget_id: UUID, data: CategoryCreate, db: DbSession, user: User):
    return service.create_category(db, user, budget_id, data)


@router.patch("/{category_id}", response_model=CategoryRead)
def update_category(
    budget_id: UUID, category_id: UUID, data: CategoryUpdate, db: DbSession, user: User
):
    return service.update_category(db, user, budget_id, category_id, data)


@router.delete("/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_category(budget_id: UUID, category_id: UUID, db: DbSession, user: User):
    service.delete_category(db, user, budget_id, category_id)
