from uuid import UUID

from fastapi import APIRouter, Query

from app.dependencies import DbSession, User
from app.schemas import AuditEntryRead
from app.services import audit as service

router = APIRouter(prefix="/budgets/{budget_id}", tags=["audit"])


@router.get("/audit", response_model=list[AuditEntryRead])
def list_audit(
    budget_id: UUID,
    db: DbSession,
    user: User,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    """Who changed what in the budget, newest first. Still available after the budget is deleted."""
    return service.list_audit(db, user, budget_id, limit, offset)
