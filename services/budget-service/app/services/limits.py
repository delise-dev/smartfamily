"""Limit warnings: did an expense push spending over 80% or 100% of a limit?

Checked for the budget's total limit and for the limits of the categories the
expense touches. An event is sent only when spending *crosses* a threshold,
not every time it is above it:
- budget_limit_warning: spent was below 80% of the limit, and is now at least 80%;
- budget_limit_exceeded: spent was at most the limit, and is now above it.
If one expense crosses both, only budget_limit_exceeded is sent.

If spending later drops (an expense is deleted or reduced) and crosses again,
the event is sent again. Changing a limit itself sends nothing.

Two expenses added at the same moment could both miss a crossing (each sees
the other's spending as not there yet). To prevent that, lock_budget() makes
expense changes of one budget wait for each other.
"""
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Budget, Category, Expense

WARNING_SHARE = Decimal("0.8")

# None stands for the budget as a whole (its total limit).
Scope = UUID | None


def lock_budget(db: Session, budget_id: UUID) -> None:
    """SELECT ... FOR UPDATE on the budget row, until the transaction ends."""
    db.execute(select(Budget.id).where(Budget.id == budget_id).with_for_update())


def spent(db: Session, budget_id: UUID, scopes: set[Scope]) -> dict[Scope, Decimal]:
    """Spent so far: in the whole budget (key None) and in each given category."""
    result: dict[Scope, Decimal] = {
        None: db.scalar(
            select(func.coalesce(func.sum(Expense.amount), 0)).where(Expense.budget_id == budget_id)
        )
    }
    category_ids = scopes - {None}
    if category_ids:
        rows = db.execute(
            select(Expense.category_id, func.sum(Expense.amount))
            .where(Expense.category_id.in_(category_ids))
            .group_by(Expense.category_id)
        ).all()
        sums = dict(rows)
        for category_id in category_ids:
            result[category_id] = sums.get(category_id, Decimal(0))
    return result


def crossings(
    db: Session,
    budget: Budget,
    before: dict[Scope, Decimal],
    after: dict[Scope, Decimal],
) -> list[tuple[str, dict]]:
    """The events to publish (after the commit), as (event name, data)."""
    limits: dict[Scope, Decimal] = {None: budget.total_limit}
    category_ids = set(after) - {None}
    if category_ids:
        limits.update(
            db.execute(
                select(Category.id, Category.limit_amount).where(Category.id.in_(category_ids))
            ).all()
        )

    events = []
    for scope, limit in limits.items():
        old, new = before.get(scope, Decimal(0)), after[scope]
        if old <= limit < new:
            event = "budget_limit_exceeded"
        elif old < limit * WARNING_SHARE <= new:
            event = "budget_limit_warning"
        else:
            continue
        events.append((event, {
            "family_id": budget.family_id,
            "budget_id": budget.id,
            "category_id": scope,
            "limit": limit,
            "spent": new,
            "currency": budget.currency,
        }))
    return events
