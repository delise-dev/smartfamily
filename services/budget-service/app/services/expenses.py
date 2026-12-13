from collections.abc import Callable
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import events
from app.auth import CurrentUser
from app.errors import BusinessRuleError, NotFoundError
from app.metrics import EXPENSES_ADDED
from app.models import Budget, Category, Expense
from app.schemas import ExpenseCreate, ExpenseUpdate
from app.services import audit, limits
from app.services.budgets import check_version, get_budget


def check_category(db: Session, budget_id: UUID, category_id: UUID | None) -> None:
    """An expense (or a planned one) can only use a category of its own budget."""
    if category_id is None:
        return
    found = db.scalar(
        select(Category.id).where(Category.id == category_id, Category.budget_id == budget_id)
    )
    if found is None:
        raise BusinessRuleError("category_id is not a category of this budget")


def get_expense(db: Session, user: CurrentUser, budget_id: UUID, expense_id: UUID) -> Expense:
    stmt = (
        select(Expense)
        .join(Budget)
        .where(
            Expense.id == expense_id,
            Expense.budget_id == budget_id,
            Budget.family_id == user.family_id,
        )
    )
    expense = db.scalar(stmt)
    if expense is None:
        raise NotFoundError("Expense")
    return expense


def list_expenses(
    db: Session,
    user: CurrentUser,
    budget_id: UUID,
    category_id: UUID | None = None,
    user_id: UUID | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[Expense]:
    get_budget(db, user, budget_id)  # 404 if it isn't this family's budget
    stmt = select(Expense).where(Expense.budget_id == budget_id)
    if category_id is not None:
        stmt = stmt.where(Expense.category_id == category_id)
    if user_id is not None:
        stmt = stmt.where(Expense.user_id == user_id)
    stmt = stmt.order_by(Expense.spent_at.desc(), Expense.created_at.desc()).limit(limit).offset(offset)
    return list(db.scalars(stmt))


def add_expense(
    db: Session, user: CurrentUser, budget: Budget, data: ExpenseCreate
) -> tuple[Expense, Callable[[], None]]:
    """Adds an expense to the session, with its audit row, but doesn't commit.

    Returns the expense and a function to call after the caller's db.commit():
    it counts the metric and publishes expense_added and any limit events.
    Used by create_expense() and by paying a planned expense.
    """
    check_category(db, budget.id, data.category_id)
    limits.lock_budget(db, budget.id)
    scopes = {None, data.category_id}
    spent_before = limits.spent(db, budget.id, scopes)

    expense = Expense(budget_id=budget.id, user_id=user.user_id, **data.model_dump())
    db.add(expense)
    audit.log_create(db, user, expense)
    limit_events = limits.crossings(db, budget, spent_before, limits.spent(db, budget.id, scopes))

    def after_commit() -> None:
        EXPENSES_ADDED.inc()
        events.publish("expense_added", {
            "family_id": budget.family_id,
            "budget_id": budget.id,
            "expense_id": expense.id,
            "user_id": expense.user_id,
            "category_id": expense.category_id,
            "amount": expense.amount,
            "currency": budget.currency,
        })
        for event, event_data in limit_events:
            events.publish(event, event_data)

    return expense, after_commit


def create_expense(db: Session, user: CurrentUser, budget_id: UUID, data: ExpenseCreate) -> Expense:
    budget = get_budget(db, user, budget_id)
    expense, after_commit = add_expense(db, user, budget, data)
    db.commit()
    after_commit()
    return expense


def update_expense(
    db: Session, user: CurrentUser, budget_id: UUID, expense_id: UUID, data: ExpenseUpdate
) -> Expense:
    expense = get_expense(db, user, budget_id, expense_id)
    check_version(expense, data.version)
    before = audit.snapshot(expense)

    changes = data.changes()
    if "category_id" in changes:
        check_category(db, budget_id, changes["category_id"])

    # A bigger amount or another category can push a limit over 80% / 100%.
    limits.lock_budget(db, budget_id)
    scopes = {None, expense.category_id, changes.get("category_id", expense.category_id)}
    spent_before = limits.spent(db, budget_id, scopes)

    for field, value in changes.items():
        setattr(expense, field, value)
    audit.log_update(db, user, expense, before)
    # Querying flushes the UPDATE ... WHERE version = <old>; a race ends in 409.
    spent_after = limits.spent(db, budget_id, scopes)
    limit_events = limits.crossings(db, db.get(Budget, budget_id), spent_before, spent_after)
    db.commit()

    for event, data in limit_events:
        events.publish(event, data)
    return expense


def delete_expense(db: Session, user: CurrentUser, budget_id: UUID, expense_id: UUID) -> None:
    expense = get_expense(db, user, budget_id, expense_id)
    audit.log_delete(db, user, expense)
    db.delete(expense)
    db.commit()
