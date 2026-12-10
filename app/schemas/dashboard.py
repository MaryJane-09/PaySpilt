from datetime import date
from typing import Literal

from pydantic import BaseModel

from app.schemas.split_run import SplitRunResponse
from app.schemas.wallet import WalletResponse


class DashboardSummary(BaseModel):
    currency: str = "NGN"
    salary_account_status: Literal["not_provisioned", "pending", "active", "failed"] = "not_provisioned"
    salary_account_name: str | None = None
    salary_account_number: str | None = None
    salary_bank_name: str | None = None
    salary_available_kobo: int
    salary_remaining_kobo: int
    salary_received_this_month_kobo: int
    wallet_balance_kobo: int
    successfully_allocated_this_month_kobo: int
    expected_salary_day: int | None
    next_expected_salary_date: date | None
    next_expected_split_date: date | None
    verification_status: str
    wallets: list[WalletResponse]
    recent_splits: list[SplitRunResponse]
