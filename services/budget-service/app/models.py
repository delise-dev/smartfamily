import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

Money = Numeric(12, 2)

RECURRENCES = ("none", "monthly")
PLANNED_STATUSES = ("planned", "paid", "skipped")


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Budget(TimestampMixin, Base):
    __tablename__ = "budgets"
    __table_args__ = (
        CheckConstraint("period_end >= period_start", name="period_valid"),
        CheckConstraint("total_limit > 0", name="total_limit_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    family_id: Mapped[uuid.UUID] = mapped_column(index=True)
    name: Mapped[str] = mapped_column(String(100))
    period_start: Mapped[date]
    period_end: Mapped[date]
    total_limit: Mapped[Decimal] = mapped_column(Money)
    currency: Mapped[str] = mapped_column(String(3))
    version: Mapped[int] = mapped_column()
    created_by: Mapped[uuid.UUID]

    categories: Mapped[list["Category"]] = relationship(
        back_populates="budget",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="Category.name",
    )

    # version_id_col: SQLAlchemy sets version=1 on insert, increments it on every
    # update and adds "WHERE version = <old>" to UPDATE/DELETE (optimistic locking).
    # eager_defaults: fetch server-side values (updated_at) right after UPDATE.
    __mapper_args__ = {"version_id_col": version, "eager_defaults": True}


class Category(Base):
    __tablename__ = "categories"
    __table_args__ = (
        UniqueConstraint("budget_id", "name"),
        CheckConstraint("limit_amount > 0", name="limit_amount_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    budget_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("budgets.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(100))
    limit_amount: Mapped[Decimal] = mapped_column(Money)
    version: Mapped[int] = mapped_column()

    budget: Mapped[Budget] = relationship(back_populates="categories")

    __mapper_args__ = {"version_id_col": version}


class Expense(TimestampMixin, Base):
    __tablename__ = "expenses"
    __table_args__ = (CheckConstraint("amount > 0", name="amount_positive"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    budget_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("budgets.id", ondelete="CASCADE"), index=True
    )
    category_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("categories.id", ondelete="SET NULL"), index=True
    )
    user_id: Mapped[uuid.UUID]
    amount: Mapped[Decimal] = mapped_column(Money)
    description: Mapped[str | None] = mapped_column(String(255))
    spent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column()

    __mapper_args__ = {"version_id_col": version, "eager_defaults": True}


class PlannedExpense(TimestampMixin, Base):
    """A future expense: one row per payment. A monthly item creates the next
    month's row when it is paid or skipped (see app/services/planned.py)."""

    __tablename__ = "planned_expenses"
    __table_args__ = (
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint(f"recurrence IN {RECURRENCES}", name="recurrence_valid"),
        CheckConstraint(f"status IN {PLANNED_STATUSES}", name="status_valid"),
        Index("ix_planned_expenses_budget_id_due_date", "budget_id", "due_date"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    budget_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("budgets.id", ondelete="CASCADE"))
    category_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("categories.id", ondelete="SET NULL"), index=True
    )
    description: Mapped[str] = mapped_column(String(255))
    amount: Mapped[Decimal] = mapped_column(Money)
    due_date: Mapped[date]
    recurrence: Mapped[str] = mapped_column(String(20), default="none")
    status: Mapped[str] = mapped_column(String(20), default="planned")
    # The expense created when it was paid. Kept as null if that expense is deleted.
    expense_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("expenses.id", ondelete="SET NULL")
    )
    created_by: Mapped[uuid.UUID]
    version: Mapped[int] = mapped_column()

    __mapper_args__ = {"version_id_col": version, "eager_defaults": True}


class AuditLog(Base):
    """Who changed what, and when. Append-only: rows are never updated or deleted.

    No foreign keys: the history must survive deleting the budget it describes.
    family_id is stored so the history of a deleted budget is still visible to
    its family only.
    """

    __tablename__ = "audit_log"
    __table_args__ = (
        CheckConstraint("action IN ('create', 'update', 'delete')", name="action_valid"),
        CheckConstraint(
            "entity_type IN ('budget', 'category', 'expense', 'planned_expense')",
            name="entity_type_valid",
        ),
        Index("ix_audit_log_budget_id_id", "budget_id", "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    family_id: Mapped[uuid.UUID]
    budget_id: Mapped[uuid.UUID]
    user_id: Mapped[uuid.UUID]
    action: Mapped[str] = mapped_column(String(20))
    entity_type: Mapped[str] = mapped_column(String(20))
    entity_id: Mapped[uuid.UUID]
    # {"field": {"old": ..., "new": ...}}; see app/services/audit.py
    changes: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class FamilyDeparture(Base):
    """A member left a family (or was removed): from `family_left` events of user-service.

    Tokens are checked without calling user-service, so a token issued before the
    member left would otherwise keep working until it expires. app/auth.py rejects
    tokens for this family issued at or before `left_at`; a token issued after the
    member rejoins is newer, so it works. One row per member and family, with the
    latest departure. Rows older than a day are deleted: by then every token issued
    before the departure has expired (user-service issues them for 60 minutes).
    """

    __tablename__ = "family_departures"

    user_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    family_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    left_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
