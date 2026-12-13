"""planned_expenses table; audit_log accepts planned_expense

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-13
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_ENTITY_TYPES = "entity_type IN ('budget', 'category', 'expense')"
NEW_ENTITY_TYPES = "entity_type IN ('budget', 'category', 'expense', 'planned_expense')"


def upgrade() -> None:
    op.create_table(
        "planned_expenses",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("budget_id", sa.Uuid(), nullable=False),
        sa.Column("category_id", sa.Uuid(), nullable=True),
        sa.Column("description", sa.String(255), nullable=False),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("recurrence", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("expense_id", sa.Uuid(), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("amount > 0", name=op.f("ck_planned_expenses_amount_positive")),
        sa.CheckConstraint(
            "recurrence IN ('none', 'monthly')", name=op.f("ck_planned_expenses_recurrence_valid")
        ),
        sa.CheckConstraint(
            "status IN ('planned', 'paid', 'skipped')", name=op.f("ck_planned_expenses_status_valid")
        ),
        sa.ForeignKeyConstraint(
            ["budget_id"], ["budgets.id"],
            name=op.f("fk_planned_expenses_budget_id_budgets"), ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["category_id"], ["categories.id"],
            name=op.f("fk_planned_expenses_category_id_categories"), ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["expense_id"], ["expenses.id"],
            name=op.f("fk_planned_expenses_expense_id_expenses"), ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_planned_expenses")),
    )
    op.create_index(
        "ix_planned_expenses_budget_id_due_date", "planned_expenses", ["budget_id", "due_date"]
    )
    op.create_index(op.f("ix_planned_expenses_category_id"), "planned_expenses", ["category_id"])

    op.drop_constraint(op.f("ck_audit_log_entity_type_valid"), "audit_log", type_="check")
    op.create_check_constraint(op.f("ck_audit_log_entity_type_valid"), "audit_log", NEW_ENTITY_TYPES)


def downgrade() -> None:
    op.execute("DELETE FROM audit_log WHERE entity_type = 'planned_expense'")
    op.drop_constraint(op.f("ck_audit_log_entity_type_valid"), "audit_log", type_="check")
    op.create_check_constraint(op.f("ck_audit_log_entity_type_valid"), "audit_log", OLD_ENTITY_TYPES)
    op.drop_table("planned_expenses")
