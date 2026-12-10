from uuid import UUID

from fastapi import APIRouter

from app.dependencies import DbSession, User
from app.schemas import BalanceRead, ReportRead
from app.services import reports as service

router = APIRouter(prefix="/budgets/{budget_id}", tags=["reports"])


@router.get("/balance", response_model=BalanceRead)
def get_balance(budget_id: UUID, db: DbSession, user: User):
    """Limit, spent, remaining. Used by shopping-service to compare a list with the budget."""
    return service.get_balance(db, user, budget_id)


@router.get("/report", response_model=ReportRead)
def get_report(budget_id: UUID, db: DbSession, user: User):
    """Breakdown of spending by category and by family member."""
    return service.get_report(db, user, budget_id)
