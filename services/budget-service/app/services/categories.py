from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import CurrentUser
from app.errors import ConflictError, NotFoundError
from app.models import Budget, Category
from app.schemas import CategoryCreate, CategoryUpdate
from app.services.budgets import check_version, get_budget


def _duplicate_name(name: str) -> ConflictError:
    return ConflictError(f"Category '{name}' already exists in this budget")


def _name_taken(db: Session, budget_id: UUID, name: str, exclude_id: UUID | None = None) -> bool:
    stmt = select(Category.id).where(Category.budget_id == budget_id, Category.name == name)
    if exclude_id is not None:
        stmt = stmt.where(Category.id != exclude_id)
    return db.scalar(stmt) is not None


def _commit_or_duplicate(db: Session, name: str) -> None:
    """The unique constraint is the final guard if two requests race."""
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if "uq_categories_budget_id_name" in str(exc.orig):
            raise _duplicate_name(name) from exc
        raise


def get_category(db: Session, user: CurrentUser, budget_id: UUID, category_id: UUID) -> Category:
    stmt = (
        select(Category)
        .join(Budget)
        .where(
            Category.id == category_id,
            Category.budget_id == budget_id,
            Budget.family_id == user.family_id,
        )
    )
    category = db.scalar(stmt)
    if category is None:
        raise NotFoundError("Category")
    return category


def create_category(
    db: Session, user: CurrentUser, budget_id: UUID, data: CategoryCreate
) -> Category:
    get_budget(db, user, budget_id)  # 404 if it isn't this family's budget
    if _name_taken(db, budget_id, data.name):
        raise _duplicate_name(data.name)

    category = Category(budget_id=budget_id, **data.model_dump())
    db.add(category)
    _commit_or_duplicate(db, data.name)
    return category


def update_category(
    db: Session, user: CurrentUser, budget_id: UUID, category_id: UUID, data: CategoryUpdate
) -> Category:
    category = get_category(db, user, budget_id, category_id)
    check_version(category, data.version)

    changes = data.changes()
    if "name" in changes and _name_taken(db, budget_id, changes["name"], exclude_id=category_id):
        raise _duplicate_name(changes["name"])

    for field, value in changes.items():
        setattr(category, field, value)
    _commit_or_duplicate(db, category.name)
    return category


def delete_category(db: Session, user: CurrentUser, budget_id: UUID, category_id: UUID) -> None:
    """Expenses of the deleted category are kept, with category_id set to null."""
    category = get_category(db, user, budget_id, category_id)
    db.delete(category)
    db.commit()
