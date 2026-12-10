"""Balance and report. Nothing is stored: everything is summed from expenses."""
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import CurrentUser
from app.models import Budget, Category, Expense
from app.schemas import BalanceRead, CategoryReport, MemberReport, ReportRead
from app.services.budgets import get_budget

CENT = Decimal("0.01")
ZERO = Decimal("0")


def _money(value: Decimal | int | None) -> Decimal:
    return Decimal(value or 0).quantize(CENT)


def _percent(part: Decimal, whole: Decimal) -> float:
    return round(float(part / whole * 100), 1) if whole else 0.0


def _total_spent(db: Session, budget_id: UUID) -> Decimal:
    return _money(db.scalar(select(func.sum(Expense.amount)).where(Expense.budget_id == budget_id)))


def _balance(budget: Budget, spent: Decimal) -> BalanceRead:
    return BalanceRead(
        budget_id=budget.id,
        currency=budget.currency,
        total_limit=_money(budget.total_limit),
        spent=spent,
        remaining=_money(budget.total_limit - spent),
        used_percent=_percent(spent, budget.total_limit),
    )


def get_balance(db: Session, user: CurrentUser, budget_id: UUID) -> BalanceRead:
    budget = get_budget(db, user, budget_id)
    return _balance(budget, _total_spent(db, budget_id))


def get_report(db: Session, user: CurrentUser, budget_id: UUID) -> ReportRead:
    budget = get_budget(db, user, budget_id)
    spent = _total_spent(db, budget_id)

    # Every category of the budget with the sum of its expenses (0 if none).
    category_rows = db.execute(
        select(
            Category.id,
            Category.name,
            Category.limit_amount,
            func.coalesce(func.sum(Expense.amount), ZERO),
        )
        .outerjoin(Expense, Expense.category_id == Category.id)
        .where(Category.budget_id == budget_id)
        .group_by(Category.id)
        .order_by(Category.name)
    ).all()

    uncategorized = _money(
        db.scalar(
            select(func.sum(Expense.amount)).where(
                Expense.budget_id == budget_id, Expense.category_id.is_(None)
            )
        )
    )

    member_rows = db.execute(
        select(Expense.user_id, func.sum(Expense.amount), func.count(Expense.id))
        .where(Expense.budget_id == budget_id)
        .group_by(Expense.user_id)
        .order_by(func.sum(Expense.amount).desc(), Expense.user_id)
    ).all()

    return ReportRead(
        budget_id=budget.id,
        name=budget.name,
        period_start=budget.period_start,
        period_end=budget.period_end,
        currency=budget.currency,
        total=_balance(budget, spent),
        by_category=[
            CategoryReport(
                category_id=cat_id,
                name=name,
                limit_amount=_money(limit),
                spent=_money(cat_spent),
                remaining=_money(limit - cat_spent),
                used_percent=_percent(cat_spent, limit),
            )
            for cat_id, name, limit, cat_spent in category_rows
        ],
        uncategorized_spent=uncategorized,
        by_member=[
            MemberReport(
                user_id=user_id,
                spent=_money(member_spent),
                expense_count=count,
                share_percent=_percent(member_spent, spent),
            )
            for user_id, member_spent, count in member_rows
        ],
    )
