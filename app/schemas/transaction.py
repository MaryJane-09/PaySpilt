import uuid
from datetime import datetime

from pydantic import BaseModel


class TransactionResponse(BaseModel):
    id: uuid.UUID
    reference: str
    transaction_type: str
    destination_type: str
    amount_kobo: int
    available_kobo: int | None
    status: str
    beneficiary_id: uuid.UUID | None
    wallet_id: uuid.UUID | None
    split_run_id: uuid.UUID | None
    rule_id: uuid.UUID | None
    provider_reference: str | None
    failure_reason: str | None
    created_at: datetime
