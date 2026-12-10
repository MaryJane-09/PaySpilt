import calendar
from datetime import date, datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.ledger import LedgerAccount
from app.models.split_run import SplitRun
from app.models.transfer import Transfer
from app.models.user import User
from app.models.wallet import Wallet
from app.models.salary_account import SalaryAccount
from app.models.salary_payment import SalaryPayment
from app.routers.split_runs import _response as split_run_response
from app.routers.wallets import _response as wallet_response
from app.schemas.dashboard import DashboardSummary
from app.security.deps import get_current_user
from app.services import ledger

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


def _next_expected_date(day: int | None, today: date) -> date | None:
    if day is None:
        return None
    month = today.month
    year = today.year
    clamped_day = min(day, calendar.monthrange(year, month)[1])
    candidate = date(year, month, clamped_day)
    if candidate < today:
        month = 1 if month == 12 else month + 1
        year = year + 1 if today.month == 12 else year
        clamped_day = min(day, calendar.monthrange(year, month)[1])
        candidate = date(year, month, clamped_day)
    return candidate


@router.get("/summary", response_model=DashboardSummary)
def dashboard_summary(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    collection_code = f"user:{user.id}:collection"
    collection = db.scalar(select(LedgerAccount).where(LedgerAccount.code == collection_code))
    salary_balance = ledger.get_balance(db, collection.id) if collection else 0
    salary_account = db.scalar(
        select(SalaryAccount).where(SalaryAccount.user_id == user.id)
    )

    wallets = db.scalars(
        select(Wallet)
        .where(Wallet.user_id == user.id, Wallet.deleted_at.is_(None))
        .order_by(Wallet.created_at.desc())
    ).all()
    wallet_views = [wallet_response(db, wallet) for wallet in wallets]
    wallet_total = sum(wallet.balance_kobo for wallet in wallet_views)

    now = datetime.now(ZoneInfo("Africa/Lagos"))
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    allocated = int(
        db.scalar(
            select(func.coalesce(func.sum(Transfer.amount_kobo), 0)).where(
                Transfer.user_id == user.id,
                Transfer.status == "success",
                Transfer.created_at >= month_start,
            )
        )
    )
    salary_received = int(
        db.scalar(
            select(func.coalesce(func.sum(SalaryPayment.amount_kobo), 0)).where(
                SalaryPayment.user_id == user.id,
                SalaryPayment.status == "confirmed",
                SalaryPayment.created_at >= month_start,
            )
        )
    )
    recent = db.scalars(
        select(SplitRun)
        .where(SplitRun.user_id == user.id)
        .order_by(SplitRun.created_at.desc())
        .limit(5)
    ).all()
    expected_date = _next_expected_date(user.expected_salary_day, now.date())
    return DashboardSummary(
        salary_account_status=salary_account.status if salary_account else "not_provisioned",
        salary_account_name=salary_account.account_name if salary_account else None,
        salary_account_number=salary_account.account_number if salary_account else None,
        salary_bank_name=salary_account.bank_name if salary_account else None,
        salary_available_kobo=salary_balance,
        salary_remaining_kobo=salary_balance,
        salary_received_this_month_kobo=salary_received,
        wallet_balance_kobo=wallet_total,
        successfully_allocated_this_month_kobo=allocated,
        expected_salary_day=user.expected_salary_day,
        next_expected_salary_date=expected_date,
        next_expected_split_date=expected_date,
        verification_status=user.kyc_status,
        wallets=wallet_views,
        recent_splits=[split_run_response(db, run) for run in recent],
    )
