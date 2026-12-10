from uuid import UUID

from fastapi import APIRouter, Query, status

from app.dependencies import DbSession, User
from app.schemas import BudgetCreate, BudgetDetail, BudgetRead, BudgetUpdate
from app.services import budgets as service

router = APIRouter(prefix="/budgets", tags=["budgets"])


@router.post("", response_model=BudgetRead, status_code=status.HTTP_201_CREATED)
def create_budget(data: BudgetCreate, db: DbSession, user: User):
    return service.create_budget(db, user, data)


@router.get("", response_model=list[BudgetRead])
def list_budgets(
    db: DbSession,
    user: User,
    active: bool | None = Query(None, description="true: only budgets whose period includes today"),
):
    return service.list_budgets(db, user, active)


@router.get("/{budget_id}", response_model=BudgetDetail)
def get_budget(budget_id: UUID, db: DbSession, user: User):
    return service.get_budget(db, user, budget_id, with_categories=True)


@router.patch("/{budget_id}", response_model=BudgetRead)
def update_budget(budget_id: UUID, data: BudgetUpdate, db: DbSession, user: User):
    return service.update_budget(db, user, budget_id, data)


@router.delete("/{budget_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_budget(budget_id: UUID, db: DbSession, user: User):
    service.delete_budget(db, user, budget_id)
