"""Reactions to family changes in user-service (received as events, see app/consumer.py)."""
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.auth import CurrentUser
from app.models import Budget, FamilyDeparture
from app.services import audit

# Departures are only needed while tokens issued before them can still be valid.
# user-service issues tokens for 60 minutes; a day leaves plenty of margin.
KEEP_DEPARTURES = timedelta(days=1)


def record_departure(db: Session, user_id: UUID, family_id: UUID, left_at: datetime) -> None:
    """Remembers that a member left a family, so their older tokens stop working (app/auth.py).

    Safe to repeat, and to receive out of order: the latest departure is kept.
    Does not commit: the caller commits, together with anything else it changes.
    """
    statement = insert(FamilyDeparture).values(user_id=user_id, family_id=family_id, left_at=left_at)
    db.execute(statement.on_conflict_do_update(
        index_elements=[FamilyDeparture.user_id, FamilyDeparture.family_id],
        set_={"left_at": func.greatest(FamilyDeparture.left_at, statement.excluded.left_at)},
    ))
    db.execute(delete(FamilyDeparture).where(FamilyDeparture.left_at < func.now() - KEEP_DEPARTURES))


def delete_family_budgets(db: Session, family_id: UUID, deleted_by: UUID) -> int:
    """Deletes every budget of a family that no longer exists, with its categories,
    expenses and planned expenses (ON DELETE CASCADE). Returns how many budgets were deleted.

    Safe to run twice for the same family: the second run finds nothing. That matters
    because RabbitMQ may deliver the same event more than once.

    Each deletion is written to the audit log, attributed to the member whose
    leaving deleted the family. The audit log itself is kept (it is append-only).
    Does not commit: the caller commits.
    """
    budgets = list(db.scalars(select(Budget).where(Budget.family_id == family_id)))
    actor = CurrentUser(user_id=deleted_by, family_id=family_id, role="member")
    for budget in budgets:
        audit.log_delete(db, actor, budget)
        db.delete(budget)
    return len(budgets)
