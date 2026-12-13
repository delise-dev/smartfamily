from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Query, status

from app.dependencies import DbSession, User
from app.schemas import (
    CarryOverRequest,
    PlannedExpenseCreate,
    PlannedExpensePay,
    PlannedExpenseRead,
    PlannedExpenseResult,
    PlannedExpenseSkip,
    PlannedExpenseUpdate,
)
from app.services import planned as service

router = APIRouter(prefix="/budgets/{budget_id}/planned-expenses", tags=["planned expenses"])


@router.post("", response_model=PlannedExpenseRead, status_code=status.HTTP_201_CREATED)
def create_planned(budget_id: UUID, data: PlannedExpenseCreate, db: DbSession, user: User):
    return service.create_planned(db, user, budget_id, data)


@router.get("", response_model=list[PlannedExpenseRead])
def list_planned(
    budget_id: UUID,
    db: DbSession,
    user: User,
    status: Literal["planned", "paid", "skipped"] | None = Query(
        None, description="planned: only those still to pay"
    ),
    category_id: UUID | None = Query(None),
):
    """Soonest first (by due_date)."""
    return service.list_planned(db, user, budget_id, status, category_id)


@router.post("/carry-over", response_model=list[PlannedExpenseRead],
             status_code=status.HTTP_201_CREATED)
def carry_over(budget_id: UUID, data: CarryOverRequest, db: DbSession, user: User):
    """Continue another budget's monthly planned expenses in this budget.
    Returns the ones added; safe to call again."""
    return service.carry_over(db, user, budget_id, data)


@router.patch("/{planned_id}", response_model=PlannedExpenseRead)
def update_planned(
    budget_id: UUID, planned_id: UUID, data: PlannedExpenseUpdate, db: DbSession, user: User
):
    """Only while its status is planned (409 otherwise)."""
    return service.update_planned(db, user, budget_id, planned_id, data)


@router.delete("/{planned_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_planned(budget_id: UUID, planned_id: UUID, db: DbSession, user: User):
    service.delete_planned(db, user, budget_id, planned_id)


@router.post("/{planned_id}/pay", response_model=PlannedExpenseResult)
def pay_planned(
    budget_id: UUID, planned_id: UUID, data: PlannedExpensePay, db: DbSession, user: User
):
    """Record it as a real expense and mark it paid."""
    item, expense, following = service.pay_planned(db, user, budget_id, planned_id, data)
    return {"planned_expense": item, "expense": expense, "next": following}


@router.post("/{planned_id}/skip", response_model=PlannedExpenseResult)
def skip_planned(
    budget_id: UUID, planned_id: UUID, data: PlannedExpenseSkip, db: DbSession, user: User
):
    """Not needed this time: mark it skipped, without an expense."""
    item, following = service.skip_planned(db, user, budget_id, planned_id, data)
    return {"planned_expense": item, "expense": None, "next": following}
