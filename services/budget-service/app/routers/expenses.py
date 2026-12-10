from uuid import UUID

from fastapi import APIRouter, Query, status

from app.dependencies import DbSession, User
from app.schemas import ExpenseCreate, ExpenseRead, ExpenseUpdate
from app.services import expenses as service

router = APIRouter(prefix="/budgets/{budget_id}/expenses", tags=["expenses"])


@router.post("", response_model=ExpenseRead, status_code=status.HTTP_201_CREATED)
def create_expense(budget_id: UUID, data: ExpenseCreate, db: DbSession, user: User):
    return service.create_expense(db, user, budget_id, data)


@router.get("", response_model=list[ExpenseRead])
def list_expenses(
    budget_id: UUID,
    db: DbSession,
    user: User,
    category_id: UUID | None = Query(None, description="Only expenses of this category"),
    user_id: UUID | None = Query(None, description="Only expenses of this family member"),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    """Newest first (by spent_at)."""
    return service.list_expenses(db, user, budget_id, category_id, user_id, limit, offset)


@router.patch("/{expense_id}", response_model=ExpenseRead)
def update_expense(
    budget_id: UUID, expense_id: UUID, data: ExpenseUpdate, db: DbSession, user: User
):
    return service.update_expense(db, user, budget_id, expense_id, data)


@router.delete("/{expense_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_expense(budget_id: UUID, expense_id: UUID, db: DbSession, user: User):
    service.delete_expense(db, user, budget_id, expense_id)
