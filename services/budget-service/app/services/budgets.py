from datetime import date
from uuid import UUID

from sqlalchemy import and_, not_, select
from sqlalchemy.orm import Session, selectinload

from app.auth import CurrentUser
from app.errors import BusinessRuleError, NotFoundError, VersionConflictError
from app.models import Budget, Category, Expense, PlannedExpense
from app.schemas import BudgetCreate, BudgetUpdate
from app.services import audit


def check_version(record: Budget | Category | Expense | PlannedExpense, version: int) -> None:
    """Optimistic locking, step 1: compare with the version the client read."""
    if record.version != version:
        raise VersionConflictError(current_version=record.version)


def get_budget(
    db: Session, user: CurrentUser, budget_id: UUID, with_categories: bool = False
) -> Budget:
    """A budget of the user's family. Another family's budget is reported as
    not found, so we don't reveal that it exists."""
    stmt = select(Budget).where(Budget.id == budget_id, Budget.family_id == user.family_id)
    if with_categories:
        stmt = stmt.options(selectinload(Budget.categories))
    budget = db.scalar(stmt)
    if budget is None:
        raise NotFoundError("Budget")
    return budget


def list_budgets(db: Session, user: CurrentUser, active: bool | None = None) -> list[Budget]:
    stmt = (
        select(Budget)
        .where(Budget.family_id == user.family_id)
        .order_by(Budget.period_start.desc(), Budget.created_at.desc())
    )
    if active is not None:
        today = date.today()
        is_active = and_(Budget.period_start <= today, Budget.period_end >= today)
        stmt = stmt.where(is_active if active else not_(is_active))
    return list(db.scalars(stmt))


def create_budget(db: Session, user: CurrentUser, data: BudgetCreate) -> Budget:
    budget = Budget(**data.model_dump(), family_id=user.family_id, created_by=user.user_id)
    db.add(budget)
    audit.log_create(db, user, budget)
    db.commit()
    return budget


def update_budget(db: Session, user: CurrentUser, budget_id: UUID, data: BudgetUpdate) -> Budget:
    budget = get_budget(db, user, budget_id)
    check_version(budget, data.version)
    before = audit.snapshot(budget)

    for field, value in data.changes().items():
        setattr(budget, field, value)
    if budget.period_end < budget.period_start:
        raise BusinessRuleError("period_end must not be before period_start")
    audit.log_update(db, user, budget, before)

    # Step 2 happens here: SQLAlchemy runs UPDATE ... WHERE version = <old>.
    # If someone committed in between, it raises StaleDataError -> 409.
    db.commit()
    return budget


def delete_budget(db: Session, user: CurrentUser, budget_id: UUID) -> None:
    """Deletes the budget with its categories and expenses (ON DELETE CASCADE)."""
    budget = get_budget(db, user, budget_id)
    audit.log_delete(db, user, budget)
    db.delete(budget)
    db.commit()
