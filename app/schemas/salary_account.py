from datetime import datetime
from typing import Literal

from pydantic import BaseModel, SecretStr, field_validator


class SalaryAccountProvisionRequest(BaseModel):
    id_type: Literal["bvn", "nin"]
    id_number: SecretStr

    @field_validator("id_number", mode="before")
    @classmethod
    def wrap_sensitive_input(cls, value):
        if isinstance(value, SecretStr):
            return value
        return SecretStr(str(value))

    @field_validator("id_number")
    @classmethod
    def validate_identifier(cls, value: SecretStr) -> SecretStr:
        raw = value.get_secret_value()
        if len(raw) != 11 or not raw.isdigit():
            raise ValueError("The selected BVN or NIN must contain exactly 11 digits")
        return value


class SalaryAccountResponse(BaseModel):
    status: Literal["not_provisioned", "pending", "active", "failed"]
    account_reference: str | None = None
    account_name: str | None = None
    account_number: str | None = None
    bank_name: str | None = None
    currency: str = "NGN"
    created_at: datetime | None = None
