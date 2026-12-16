from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, status
from sqlalchemy import text
from sqlalchemy.orm import Session, joinedload

import models
import schemas
from database import Base, engine, get_db


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(title="SmartFamily Shopping Service", lifespan=lifespan)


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

    update_data = payload.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(item, field, value)

    if payload.is_purchased is True and item.purchased_at is None:
        item.purchased_at = datetime.now(timezone.utc)
    elif payload.is_purchased is False:
        item.purchased_at = None

    db.commit()
    db.refresh(item)
    return item


@app.delete("/items/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_item(item_id: int, db: Session = Depends(get_db)):
    item = db.get(models.ShoppingItem, item_id)
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
    db.delete(item)
    db.commit()