import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class RunNowRequest(BaseModel):
    idempotency_key: uuid.UUID


class TransferResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    rule_id: uuid.UUID
    destination_type: str
    beneficiary_id: uuid.UUID | None
    wallet_id: uuid.UUID | None
    amount_kobo: int
    available_kobo: int | None
    status: str
    failure_reason: str | None
    reference: str
    provider_reference: str | None
    created_at: datetime


class SplitRunResponse(BaseModel):
    id: uuid.UUID
    cycle_key: str
    trigger: str
    income_kobo: int
    remaining_kobo: int
    status: str
    created_at: datetime
    allocations: list[TransferResponse] = Field(default_factory=list)
