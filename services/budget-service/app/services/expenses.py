from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import CurrentUser
from app.errors import BusinessRuleError, NotFoundError
from app.models import Budget, Category, Expense
from app.schemas import ExpenseCreate, ExpenseUpdate
from app.services import audit
from app.services.budgets import check_version, get_budget


def _check_category(db: Session, budget_id: UUID, category_id: UUID | None) -> None:
    """An expense can only use a category of its own budget."""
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


def create_expense(db: Session, user: CurrentUser, budget_id: UUID, data: ExpenseCreate) -> Expense:
    get_budget(db, user, budget_id)
    _check_category(db, budget_id, data.category_id)

    expense = Expense(budget_id=budget_id, user_id=user.user_id, **data.model_dump())
    db.add(expense)
    audit.log_create(db, user, expense)
    db.commit()
    return expense


def update_expense(
    db: Session, user: CurrentUser, budget_id: UUID, expense_id: UUID, data: ExpenseUpdate
) -> Expense:
    expense = get_expense(db, user, budget_id, expense_id)
    check_version(expense, data.version)
    before = audit.snapshot(expense)

    changes = data.changes()
    if "category_id" in changes:
        _check_category(db, budget_id, changes["category_id"])

    for field, value in changes.items():
        setattr(expense, field, value)
    audit.log_update(db, user, expense, before)
    db.commit()  # UPDATE ... WHERE version = <old>; a race ends in 409
    return expense


def delete_expense(db: Session, user: CurrentUser, budget_id: UUID, expense_id: UUID) -> None:
    expense = get_expense(db, user, budget_id, expense_id)
    audit.log_delete(db, user, expense)
    db.delete(expense)
    db.commit()
