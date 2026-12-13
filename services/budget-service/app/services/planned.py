"""Planned (future) expenses.

Any family member can create, change, pay, skip or delete them; changes use the
same version check (409) and are written to the audit log, like expenses.

One row is one payment. Its status goes planned -> paid or planned -> skipped,
and only a planned one can be changed:
- pay: creates a real expense (limits, events and metrics work as for any
  expense) and links it in expense_id. Both happen in one transaction.
- skip: not needed this time; no expense.
- monthly: paying or skipping it also plans the same expense one month later,
  if that date is still within the budget period. To continue a monthly
  expense in next month's budget, use carry_over().

Planned expenses don't change `spent`; /balance and /report show them
separately (see app/services/reports.py).
"""
import calendar
from datetime import UTC, date, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import CurrentUser
from app.errors import BusinessRuleError, ConflictError, NotFoundError
from app.models import Budget, Category, Expense, PlannedExpense
from app.schemas import (
    CarryOverRequest,
    ExpenseCreate,
    PlannedExpenseCreate,
    PlannedExpensePay,
    PlannedExpenseSkip,
    PlannedExpenseUpdate,
)
from app.services import audit
from app.services.budgets import check_version, get_budget
from app.services.expenses import add_expense, check_category


def add_months(day: date, months: int) -> date:
    """The same day `months` later; the 31st becomes the last day of a shorter month."""
    index = day.month - 1 + months
    year, month = day.year + index // 12, index % 12 + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def _check_due_date(budget: Budget, due_date: date) -> None:
    if not budget.period_start <= due_date <= budget.period_end:
        raise BusinessRuleError(
            f"due_date must be within the budget period "
            f"({budget.period_start} to {budget.period_end})"
        )


def _require_planned(item: PlannedExpense) -> None:
    if item.status != "planned":
        raise ConflictError(f"This planned expense is already {item.status}")


def get_planned(db: Session, user: CurrentUser, budget_id: UUID, planned_id: UUID) -> PlannedExpense:
    stmt = (
        select(PlannedExpense)
        .join(Budget)
        .where(
            PlannedExpense.id == planned_id,
            PlannedExpense.budget_id == budget_id,
            Budget.family_id == user.family_id,
        )
    )
    item = db.scalar(stmt)
    if item is None:
        raise NotFoundError("Planned expense")
    return item


def list_planned(
    db: Session,
    user: CurrentUser,
    budget_id: UUID,
    status: str | None = None,
    category_id: UUID | None = None,
) -> list[PlannedExpense]:
    get_budget(db, user, budget_id)  # 404 if it isn't this family's budget
    stmt = select(PlannedExpense).where(PlannedExpense.budget_id == budget_id)
    if status is not None:
        stmt = stmt.where(PlannedExpense.status == status)
    if category_id is not None:
        stmt = stmt.where(PlannedExpense.category_id == category_id)
    return list(db.scalars(stmt.order_by(PlannedExpense.due_date, PlannedExpense.created_at)))


def create_planned(
    db: Session, user: CurrentUser, budget_id: UUID, data: PlannedExpenseCreate
) -> PlannedExpense:
    budget = get_budget(db, user, budget_id)
    check_category(db, budget_id, data.category_id)
    _check_due_date(budget, data.due_date)

    item = PlannedExpense(budget_id=budget_id, created_by=user.user_id, **data.model_dump())
    db.add(item)
    audit.log_create(db, user, item)
    db.commit()
    return item


def update_planned(
    db: Session, user: CurrentUser, budget_id: UUID, planned_id: UUID, data: PlannedExpenseUpdate
) -> PlannedExpense:
    item = get_planned(db, user, budget_id, planned_id)
    check_version(item, data.version)
    _require_planned(item)
    before = audit.snapshot(item)

    changes = data.changes()
    if "category_id" in changes:
        check_category(db, budget_id, changes["category_id"])
    if "due_date" in changes:
        _check_due_date(get_budget(db, user, budget_id), changes["due_date"])

    for field, value in changes.items():
        setattr(item, field, value)
    audit.log_update(db, user, item, before)
    db.commit()  # UPDATE ... WHERE version = <old>; a race ends in 409
    return item


def delete_planned(db: Session, user: CurrentUser, budget_id: UUID, planned_id: UUID) -> None:
    """Any status. Deleting a paid one keeps its expense."""
    item = get_planned(db, user, budget_id, planned_id)
    audit.log_delete(db, user, item)
    db.delete(item)
    db.commit()


def _plan_next(db: Session, user: CurrentUser, budget: Budget, item: PlannedExpense) -> PlannedExpense | None:
    """For a monthly item: the same expense a month later, if it fits the budget period."""
    if item.recurrence != "monthly":
        return None
    due_date = add_months(item.due_date, 1)
    if due_date > budget.period_end:
        return None
    following = PlannedExpense(
        budget_id=budget.id,
        category_id=item.category_id,
        description=item.description,
        amount=item.amount,
        due_date=due_date,
        recurrence="monthly",
        created_by=user.user_id,
    )
    db.add(following)
    audit.log_create(db, user, following)
    return following


def pay_planned(
    db: Session, user: CurrentUser, budget_id: UUID, planned_id: UUID, data: PlannedExpensePay
) -> tuple[PlannedExpense, Expense, PlannedExpense | None]:
    item = get_planned(db, user, budget_id, planned_id)
    check_version(item, data.version)
    _require_planned(item)
    budget = get_budget(db, user, budget_id)
    before = audit.snapshot(item)

    expense, after_commit = add_expense(db, user, budget, ExpenseCreate(
        amount=data.amount or item.amount,
        category_id=item.category_id,
        description=item.description,
        spent_at=data.spent_at or datetime.now(UTC),
    ))
    item.status, item.expense_id = "paid", expense.id
    audit.log_update(db, user, item, before)
    following = _plan_next(db, user, budget, item)
    db.commit()  # the expense and the status change are saved together, or not at all

    after_commit()
    return item, expense, following


def skip_planned(
    db: Session, user: CurrentUser, budget_id: UUID, planned_id: UUID, data: PlannedExpenseSkip
) -> tuple[PlannedExpense, PlannedExpense | None]:
    item = get_planned(db, user, budget_id, planned_id)
    check_version(item, data.version)
    _require_planned(item)
    budget = get_budget(db, user, budget_id)
    before = audit.snapshot(item)

    item.status = "skipped"
    audit.log_update(db, user, item, before)
    following = _plan_next(db, user, budget, item)
    db.commit()
    return item, following


def carry_over(
    db: Session, user: CurrentUser, budget_id: UUID, data: CarryOverRequest
) -> list[PlannedExpense]:
    """Continue the monthly planned expenses of another budget (usually last month's)
    in this one.

    Each monthly expense (same description and category name) is continued from
    its latest row in the source budget: the first monthly date after it that
    falls within this budget's period. Its category is the category with the
    same name in this budget, if there is one.

    Safe to repeat: an expense that is already planned here for that date is
    not added again.
    """
    target = get_budget(db, user, budget_id)
    if data.from_budget_id == budget_id:
        raise BusinessRuleError("from_budget_id must be another budget")
    get_budget(db, user, data.from_budget_id)  # 404 unless it is this family's budget

    rows = db.execute(
        select(PlannedExpense, Category.name)
        .outerjoin(Category, Category.id == PlannedExpense.category_id)
        .where(
            PlannedExpense.budget_id == data.from_budget_id,
            PlannedExpense.recurrence == "monthly",
        )
        .order_by(PlannedExpense.due_date, PlannedExpense.created_at)
    ).all()
    latest: dict[tuple[str, str | None], PlannedExpense] = {}
    for item, category_name in rows:  # sorted by date, so the last one wins
        latest[(item.description, category_name)] = item

    target_categories = dict(db.execute(
        select(Category.name, Category.id).where(Category.budget_id == budget_id)
    ).all())
    already_planned = set(db.execute(
        select(PlannedExpense.description, PlannedExpense.due_date).where(
            PlannedExpense.budget_id == budget_id, PlannedExpense.recurrence == "monthly"
        )
    ).all())

    created = []
    for (description, category_name), source in latest.items():
        due_date = _first_monthly_date_in(target, source.due_date)
        if due_date is None or (description, due_date) in already_planned:
            continue
        item = PlannedExpense(
            budget_id=budget_id,
            category_id=target_categories.get(category_name),
            description=description,
            amount=source.amount,
            due_date=due_date,
            recurrence="monthly",
            created_by=user.user_id,
        )
        db.add(item)
        audit.log_create(db, user, item)
        created.append(item)
    db.commit()
    return sorted(created, key=lambda item: (item.due_date, item.description))


def _first_monthly_date_in(budget: Budget, after: date) -> date | None:
    """The first date `after` + n months (n >= 1) within the budget period, if any."""
    months = (budget.period_start.year - after.year) * 12 + budget.period_start.month - after.month
    for n in (months, months + 1):
        if n < 1:
            continue
        candidate = add_months(after, n)
        if budget.period_start <= candidate <= budget.period_end:
            return candidate
    return None
