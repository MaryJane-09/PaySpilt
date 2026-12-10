import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator


class SplitRuleCreate(BaseModel):
    name: str = Field(default="Split rule", min_length=1, max_length=100)
    destination_type: Literal["beneficiary", "wallet"]
    beneficiary_id: uuid.UUID | None = None
    wallet_id: uuid.UUID | None = None
    rule_type: Literal["fixed", "percentage"]
    amount_kobo: StrictInt | None = Field(default=None, gt=0)
    basis_points: StrictInt | None = Field(default=None, ge=1, le=10000)
    priority: StrictInt = Field(default=10, ge=1, le=10)
    is_active: bool = False

    @model_validator(mode="after")
    def check_shape(self):
        if self.rule_type == "fixed":
            if self.amount_kobo is None or self.basis_points is not None:
                raise ValueError("A fixed rule needs amount_kobo and no basis_points")
        else:
            if self.basis_points is None or self.amount_kobo is not None:
                raise ValueError("A percentage rule needs basis_points and no amount_kobo")
        if self.destination_type == "beneficiary" and self.beneficiary_id is None:
            raise ValueError("A beneficiary rule needs beneficiary_id")
        if self.destination_type == "wallet" and self.wallet_id is None:
            raise ValueError("A wallet rule needs wallet_id")
        if self.destination_type != "beneficiary" and self.beneficiary_id is not None:
            raise ValueError("Only a beneficiary rule may have beneficiary_id")
        if self.destination_type != "wallet" and self.wallet_id is not None:
            raise ValueError("Only a wallet rule may have wallet_id")
        return self


class SplitRuleUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    rule_type: Literal["fixed", "percentage"] | None = None
    amount_kobo: StrictInt | None = Field(default=None, gt=0)
    basis_points: StrictInt | None = Field(default=None, ge=1, le=10000)
    priority: StrictInt | None = Field(default=None, ge=1, le=10)
    is_active: bool | None = None


class SplitRuleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    destination_type: str
    name: str
    beneficiary_id: uuid.UUID | None
    wallet_id: uuid.UUID | None
    rule_type: str
    amount_kobo: int | None
    basis_points: int | None
    priority: int
    is_active: bool
    created_at: datetime
