"""Audit log: who changed what, and when.

Every create, update and delete calls one of the log_* functions before
db.commit(). The audit row is only added to the session, so it is committed in
the same transaction as the change: if the change fails (a stale version, a
duplicate name), the audit row is rolled back with it.

`changes` has the same shape for every action, one entry per field:
    {"field": {"old": <value or null>, "new": <value or null>}}
- create: every field, old = null
- update: only the fields whose value actually changed
- delete: every field, new = null
Values are JSON-friendly: money as a string ("450.50"), UUIDs as strings,
dates and times in ISO format (times in UTC).

Database cascades are not logged separately: deleting a budget writes one
"delete budget" row (its categories and expenses go with it), and deleting a
category writes one row even though its expenses lose their category_id.
"""
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import CurrentUser
from app.errors import NotFoundError
from app.models import AuditLog, Budget, Category, Expense, PlannedExpense

Entity = Budget | Category | Expense | PlannedExpense

# The fields a user can see and change. id, version and timestamps are left out:
# they are in the row itself or change on every update.
AUDITED_FIELDS: dict[type, tuple[str, ...]] = {
    Budget: ("name", "period_start", "period_end", "total_limit", "currency"),
    Category: ("name", "limit_amount"),
    Expense: ("amount", "category_id", "description", "spent_at", "user_id"),
    PlannedExpense: (
        "description", "amount", "due_date", "category_id", "recurrence", "status", "expense_id",
    ),
}
ENTITY_TYPES: dict[type, str] = {
    Budget: "budget",
    Category: "category",
    Expense: "expense",
    PlannedExpense: "planned_expense",
}


def _to_json(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value.quantize(Decimal("0.01")))
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return value


def snapshot(entity: Entity) -> dict[str, Any]:
    """The audited fields of an entity, as JSON values. Take it before changing one."""
    return {field: _to_json(getattr(entity, field)) for field in AUDITED_FIELDS[type(entity)]}


def _add(db: Session, user: CurrentUser, action: str, entity: Entity, changes: dict) -> None:
    db.add(
        AuditLog(
            family_id=user.family_id,
            budget_id=entity.id if isinstance(entity, Budget) else entity.budget_id,
            user_id=user.user_id,
            action=action,
            entity_type=ENTITY_TYPES[type(entity)],
            entity_id=entity.id,
            changes=changes,
        )
    )


def log_create(db: Session, user: CurrentUser, entity: Entity) -> None:
    db.flush()  # assigns entity.id (and runs the INSERT, so constraint errors surface here)
    changes = {field: {"old": None, "new": value} for field, value in snapshot(entity).items()}
    _add(db, user, "create", entity, changes)


def log_update(db: Session, user: CurrentUser, entity: Entity, before: dict[str, Any]) -> None:
    """before: snapshot() taken before the change. Nothing is logged if nothing changed."""
    after = snapshot(entity)
    changes = {
        field: {"old": before[field], "new": after[field]}
        for field in after
        if before[field] != after[field]
    }
    if changes:
        _add(db, user, "update", entity, changes)


def log_delete(db: Session, user: CurrentUser, entity: Entity) -> None:
    changes = {field: {"old": value, "new": None} for field, value in snapshot(entity).items()}
    _add(db, user, "delete", entity, changes)


def list_audit(
    db: Session, user: CurrentUser, budget_id: UUID, limit: int = 100, offset: int = 0
) -> list[AuditLog]:
    """The budget's change log, newest first. Also works for a deleted budget,
    but only for the family it belonged to; for everyone else it is a 404."""
    own_rows = select(AuditLog).where(
        AuditLog.budget_id == budget_id, AuditLog.family_id == user.family_id
    )
    rows = list(db.scalars(own_rows.order_by(AuditLog.id.desc()).limit(limit).offset(offset)))
    if not rows:
        budget_exists = db.scalar(
            select(Budget.id).where(Budget.id == budget_id, Budget.family_id == user.family_id)
        )
        if budget_exists is None and db.scalar(own_rows.with_only_columns(AuditLog.id).limit(1)) is None:
            raise NotFoundError("Budget")
    return rows
