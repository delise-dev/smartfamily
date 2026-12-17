from datetime import datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict, Field


class ItemCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    quantity: int = Field(default=1, ge=1)
    price: float = Field(default=0.0, ge=0.0)


class ItemUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    quantity: Optional[int] = Field(default=None, ge=1)
    price: Optional[float] = Field(default=None, ge=0.0)
    is_purchased: Optional[bool] = None


class ItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    list_id: int
    name: str
    quantity: int
    price: float
    is_purchased: bool
    purchased_at: Optional[datetime]


class ListCreate(BaseModel):
    family_id: int = Field(..., ge=1)
    title: str = Field(..., min_length=1, max_length=200)
    reminder_at: Optional[datetime] = None


class ListUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=200)
    reminder_at: Optional[datetime] = None


class ListResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    family_id: int
    title: str
    reminder_at: Optional[datetime] = None
    created_at: datetime
    items: list[ItemResponse] = []


class SuggestionResponse(BaseModel):
    name: str
    purchase_count: int
    avg_price: float
    last_purchased_at: Optional[datetime] = None


class ReminderResponse(BaseModel):
    list_id: int
    family_id: int
    title: str
    reminder_at: datetime
    unpurchased_count: int
    is_overdue: bool