"""Reactions to family changes in user-service (received as events, see app/consumer.py)."""
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import CurrentUser
from app.models import Budget
from app.services import audit


def delete_family_budgets(db: Session, family_id: UUID, deleted_by: UUID) -> int:
    """Deletes every budget of a family that no longer exists, with its categories,
    expenses and planned expenses (ON DELETE CASCADE). Returns how many budgets were deleted.

    Safe to run twice for the same family: the second run finds nothing. That matters
    because RabbitMQ may deliver the same event more than once.

    Each deletion is written to the audit log, attributed to the member whose
    leaving deleted the family. The audit log itself is kept (it is append-only).
    """
    budgets = list(db.scalars(select(Budget).where(Budget.family_id == family_id)))
    actor = CurrentUser(user_id=deleted_by, family_id=family_id, role="member")
    for budget in budgets:
        audit.log_delete(db, actor, budget)
        db.delete(budget)
    db.commit()
    return len(budgets)
