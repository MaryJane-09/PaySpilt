import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_serializer


class BeneficiaryCreate(BaseModel):
    label: str = Field(min_length=1, max_length=100)
    category: Literal["family", "personal", "rent", "utilities", "education", "bills", "other"]
    bank_code: str = Field(pattern=r"^\d{3,6}$")
    account_number: str = Field(pattern=r"^\d{10}$")
    narration: str | None = Field(default=None, max_length=140)


class BeneficiaryUpdate(BaseModel):
    label: str = Field(min_length=1, max_length=100)


class BeneficiaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    label: str
    category: str
    bank_code: str
    account_number: str
    account_name: str
    narration: str | None
    created_at: datetime

    @field_serializer("account_number")
    def mask_account_number(self, value: str) -> str:
        return f"••••••{value[-4:]}"
