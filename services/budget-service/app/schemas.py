"""Request and response formats.

Money is a Decimal with at most 2 decimal places. In JSON it is sent as a
string ("450.50") so no precision is lost; numbers are accepted on input too.
"""
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Annotated, Any, ClassVar, Literal
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

Money = Annotated[
    Decimal,
    Field(gt=0, max_digits=12, decimal_places=2, examples=["30000.00"]),
    AfterValidator(lambda v: v.quantize(Decimal("0.01"))),
]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Currency = Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]
Version = Annotated[
    int,
    Field(ge=1, description="The version you last read. A stale one is answered with 409."),
]


class PatchModel(BaseModel):
    """Base for PATCH bodies: omitted fields stay unchanged.

    null is rejected, except for fields listed in nullable_fields, where null
    means "clear this value".
    """

    model_config = ConfigDict(extra="forbid")
    nullable_fields: ClassVar[frozenset[str]] = frozenset()

    @model_validator(mode="after")
    def reject_nulls(self):
        nulls = [
            name
            for name in self.model_fields_set - self.nullable_fields
            if getattr(self, name) is None
        ]
        if nulls:
            raise ValueError(f"these fields cannot be null: {', '.join(sorted(nulls))}")
        return self

    def changes(self) -> dict:
        return self.model_dump(exclude_unset=True, exclude={"version"})


# --- Categories -------------------------------------------------------------

class CategoryCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name
    limit_amount: Money


class CategoryUpdate(PatchModel):
    version: Version
    name: Name | None = None
    limit_amount: Money | None = None


class CategoryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    budget_id: UUID
    name: str
    limit_amount: Decimal
    version: int


# --- Budgets ----------------------------------------------------------------

class BudgetCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name
    period_start: date
    period_end: date
    total_limit: Money
    currency: Currency = "UAH"

    @model_validator(mode="after")
    def check_period(self):
        if self.period_end < self.period_start:
            raise ValueError("period_end must not be before period_start")
        return self


class BudgetUpdate(PatchModel):
    version: Version
    name: Name | None = None
    period_start: date | None = None
    period_end: date | None = None
    total_limit: Money | None = None
    currency: Currency | None = None


class BudgetRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    family_id: UUID
    name: str
    period_start: date
    period_end: date
    total_limit: Decimal
    currency: str
    version: int
    created_by: UUID
    created_at: datetime
    updated_at: datetime


class BudgetDetail(BudgetRead):
    categories: list[CategoryRead]


# --- Expenses ---------------------------------------------------------------

def _to_utc(value: datetime) -> datetime:
    """Store and return times in UTC. A time without a timezone is taken as UTC."""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


Description = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
SpentAt = Annotated[datetime, AfterValidator(_to_utc)]


class ExpenseCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount: Money
    category_id: UUID | None = Field(None, description="Must be a category of this budget.")
    description: Description | None = None
    spent_at: SpentAt = Field(
        default_factory=lambda: datetime.now(UTC),
        description="When the money was spent. Default: now. Without a timezone, UTC is assumed.",
    )


class ExpenseUpdate(PatchModel):
    nullable_fields = frozenset({"category_id", "description"})

    version: Version
    amount: Money | None = None
    category_id: UUID | None = Field(None, description="null removes the category.")
    description: Description | None = Field(None, description="null clears the description.")
    spent_at: SpentAt | None = None


class ExpenseRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    budget_id: UUID
    category_id: UUID | None
    user_id: UUID
    amount: Decimal
    description: str | None
    spent_at: datetime
    version: int
    created_at: datetime
    updated_at: datetime


# --- Balance and report -----------------------------------------------------

class BalanceRead(BaseModel):
    """remaining is negative when the limit is exceeded; used_percent can go over 100."""

    budget_id: UUID
    currency: str
    total_limit: Decimal
    spent: Decimal
    remaining: Decimal
    used_percent: float
    planned: Decimal = Field(description="Planned expenses not yet paid or skipped.")
    remaining_after_planned: Decimal = Field(description="remaining minus planned.")


class CategoryReport(BaseModel):
    category_id: UUID
    name: str
    limit_amount: Decimal
    spent: Decimal
    remaining: Decimal
    used_percent: float
    planned: Decimal = Field(description="Planned expenses of this category not yet paid or skipped.")


class MemberReport(BaseModel):
    user_id: UUID
    spent: Decimal
    expense_count: int
    share_percent: float = Field(description="This member's share of everything spent in the budget.")


class ReportRead(BaseModel):
    budget_id: UUID
    name: str
    period_start: date
    period_end: date
    currency: str
    total: BalanceRead
    by_category: list[CategoryReport] = Field(description="All categories, including unused ones; by name.")
    uncategorized_spent: Decimal = Field(description="Sum of expenses without a category.")
    uncategorized_planned: Decimal = Field(description="Planned expenses without a category.")
    by_member: list[MemberReport] = Field(description="Members who have expenses; biggest spender first.")


# --- Audit log --------------------------------------------------------------

class FieldChange(BaseModel):
    old: Any = Field(description="null on create")
    new: Any = Field(description="null on delete")


class AuditEntryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    budget_id: UUID
    user_id: UUID = Field(description="Who made the change.")
    action: Literal["create", "update", "delete"]
    entity_type: Literal["budget", "category", "expense", "planned_expense"]
    entity_id: UUID
    changes: dict[str, FieldChange] = Field(
        description="Changed fields. On create and delete: every field."
    )
    created_at: datetime


# --- Planned expenses -------------------------------------------------------

Recurrence = Literal["none", "monthly"]


class PlannedExpenseCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: Description = Field(examples=["Rent"])
    amount: Money
    due_date: date = Field(description="Must be within the budget period.")
    category_id: UUID | None = Field(None, description="Must be a category of this budget.")
    recurrence: Recurrence = Field(
        "none", description="monthly: paying or skipping it plans the same expense a month later."
    )


class PlannedExpenseUpdate(PatchModel):
    nullable_fields = frozenset({"category_id"})

    version: Version
    description: Description | None = None
    amount: Money | None = None
    due_date: date | None = None
    category_id: UUID | None = Field(None, description="null removes the category.")
    recurrence: Recurrence | None = None


class PlannedExpenseRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    budget_id: UUID
    category_id: UUID | None
    description: str
    amount: Decimal
    due_date: date
    recurrence: Recurrence
    status: Literal["planned", "paid", "skipped"]
    expense_id: UUID | None = Field(description="The expense created when it was paid.")
    created_by: UUID
    version: int
    created_at: datetime
    updated_at: datetime


class PlannedExpensePay(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Version
    amount: Money | None = Field(None, description="The amount actually paid. Default: the planned amount.")
    spent_at: SpentAt | None = Field(None, description="When it was paid. Default: now.")


class PlannedExpenseSkip(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Version


class PlannedExpenseResult(BaseModel):
    planned_expense: PlannedExpenseRead
    expense: ExpenseRead | None = Field(description="The new expense; null when skipped.")
    next: PlannedExpenseRead | None = Field(
        description="Next month's planned expense, for a monthly one that still fits the budget period."
    )


class CarryOverRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    from_budget_id: UUID = Field(description="Usually last month's budget of the same family.")
