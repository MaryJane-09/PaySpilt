import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator


WalletCategory = Literal[
    "savings", "emergency", "rent", "bills", "education", "travel", "investment", "other"
]


class WalletCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    category: WalletCategory
    target_kobo: StrictInt | None = Field(default=None, gt=0)
    description: str | None = Field(default=None, max_length=500)

    @field_validator("name")
    @classmethod
    def name_not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Wallet name cannot be blank")
        return value


class WalletUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    category: WalletCategory | None = None
    target_kobo: StrictInt | None = Field(default=None, gt=0)
    description: str | None = Field(default=None, max_length=500)

    @field_validator("name")
    @classmethod
    def name_not_blank(cls, value: str | None) -> str | None:
        if value is None:
            return value
        value = value.strip()
        if not value:
            raise ValueError("Wallet name cannot be blank")
        return value


class WalletResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    category: str
    target_kobo: int | None
    description: str | None
    currency: str
    created_at: datetime
    balance_kobo: int = 0
    target_progress_percent: int | None = None
