from contextlib import asynccontextmanager
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, status
from sqlalchemy import text
from sqlalchemy.orm import Session, joinedload

import events
import metrics
import models
import schemas
from database import Base, engine, get_db

from fastapi import Depends, FastAPI, HTTPException, Query, status
from sqlalchemy import func, text


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(title="SmartFamily Shopping Service", lifespan=lifespan)
metrics.setup_metrics(app)


@app.get("/health")
def health_check(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {"status": "ok", "service": "shopping-service", "database": "connected"}


# --- Списки покупок ---

@app.post("/lists", response_model=schemas.ListResponse, status_code=status.HTTP_201_CREATED)
def create_list(payload: schemas.ListCreate, db: Session = Depends(get_db)):
    new_list = models.ShoppingList(family_id=payload.family_id, title=payload.title)
    db.add(new_list)
    db.commit()
    db.refresh(new_list)
    return new_list


@app.get("/lists", response_model=list[schemas.ListResponse])
def get_lists(family_id: Optional[int] = None, db: Session = Depends(get_db)):
    query = db.query(models.ShoppingList).options(joinedload(models.ShoppingList.items))
    if family_id is not None:
        query = query.filter(models.ShoppingList.family_id == family_id)
    return query.all()


@app.get("/lists/{list_id}", response_model=schemas.ListResponse)
def get_list(list_id: int, db: Session = Depends(get_db)):
    shopping_list = (
        db.query(models.ShoppingList)
        .options(joinedload(models.ShoppingList.items))
        .filter(models.ShoppingList.id == list_id)
        .first()
    )
    if not shopping_list:
        raise HTTPException(status_code=404, detail="Shopping list not found")
    return shopping_list


@app.delete("/lists/{list_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_list(list_id: int, db: Session = Depends(get_db)):
    shopping_list = db.get(models.ShoppingList, list_id)
    if not shopping_list:
        raise HTTPException(status_code=404, detail="Shopping list not found")
    db.delete(shopping_list)
    db.commit()


# --- Товары ---

@app.post("/lists/{list_id}/items", response_model=schemas.ItemResponse, status_code=status.HTTP_201_CREATED)
def add_item(list_id: int, payload: schemas.ItemCreate, db: Session = Depends(get_db)):
    shopping_list = db.get(models.ShoppingList, list_id)
    if not shopping_list:
        raise HTTPException(status_code=404, detail="Shopping list not found")

    item = models.ShoppingItem(
        list_id=list_id,
        name=payload.name,
        quantity=payload.quantity,
        price=payload.price,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


@app.patch("/items/{item_id}", response_model=schemas.ItemResponse)
def update_item(item_id: int, payload: schemas.ItemUpdate, db: Session = Depends(get_db)):
    item = db.get(models.ShoppingItem, item_id)
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")

    was_purchased = item.is_purchased

    update_data = payload.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(item, field, value)

    if payload.is_purchased is True and item.purchased_at is None:
        item.purchased_at = datetime.now(timezone.utc)
    elif payload.is_purchased is False:
        item.purchased_at = None

    db.commit()
    db.refresh(item)

    if not was_purchased and item.is_purchased:
        shopping_list = db.get(models.ShoppingList, item.list_id)
        unit_price = Decimal(str(item.price))
        total_amount = unit_price * item.quantity

        metrics.ITEMS_PURCHASED.inc()
        events.publish_event(
            "item_purchased",
            {
                "item_id": item.id,
                "list_id": item.list_id,
                "family_id": shopping_list.family_id if shopping_list else None,
                "name": item.name,
                "quantity": item.quantity,
                "unit_price": unit_price,
                "total_amount": total_amount,
                "purchased_at": item.purchased_at,
            },
        )

    return item


@app.delete("/items/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_item(item_id: int, db: Session = Depends(get_db)):
    item = db.get(models.ShoppingItem, item_id)
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
    db.delete(item)
    db.commit()

# --- Предложения товаров (по истории покупок и бюджету) ---

@app.get("/suggestions", response_model=list[schemas.SuggestionResponse])
def get_suggestions(
    family_id: int,
    max_price: Optional[float] = Query(default=None, ge=0.0),
    limit: int = Query(default=5, ge=1, le=50),
    db: Session = Depends(get_db),
):
    # 1. Находим названия товаров, которые уже в активных списках (ещё не куплены)
    active_rows = (
        db.query(func.lower(models.ShoppingItem.name))
        .join(models.ShoppingList, models.ShoppingItem.list_id == models.ShoppingList.id)
        .filter(
            models.ShoppingList.family_id == family_id,
            models.ShoppingItem.is_purchased.is_(False),
        )
        .all()
    )
    active_names = [row[0] for row in active_rows]

    # 2. Собираем статистику по уже купленным товарам семьи
    query = (
        db.query(
            func.min(models.ShoppingItem.name).label("name"),
            func.count(models.ShoppingItem.id).label("purchase_count"),
            func.avg(models.ShoppingItem.price).label("avg_price"),
            func.max(models.ShoppingItem.purchased_at).label("last_purchased_at"),
        )
        .join(models.ShoppingList, models.ShoppingItem.list_id == models.ShoppingList.id)
        .filter(
            models.ShoppingList.family_id == family_id,
            models.ShoppingItem.is_purchased.is_(True),
        )
    )

    if active_names:
        query = query.filter(func.lower(models.ShoppingItem.name).notin_(active_names))

    query = query.group_by(func.lower(models.ShoppingItem.name))

    # 3. Фильтр по бюджету (если указана максимальная цена)
    if max_price is not None:
        query = query.having(func.avg(models.ShoppingItem.price) <= max_price)

    rows = (
        query.order_by(
            func.count(models.ShoppingItem.id).desc(),
            func.max(models.ShoppingItem.purchased_at).desc(),
        )
        .limit(limit)
        .all()
    )

    return [
        schemas.SuggestionResponse(
            name=row.name,
            purchase_count=row.purchase_count,
            avg_price=round(float(row.avg_price or 0), 2),
            last_purchased_at=row.last_purchased_at,
        )
        for row in rows
    ]