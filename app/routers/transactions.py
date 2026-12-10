import csv
import io
import uuid
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.transfer import Transfer
from app.models.salary_payment import SalaryPayment
from app.models.salary_account import SalaryAccount
from app.models.user import User
from app.schemas.transaction import TransactionResponse
from app.security.deps import get_current_user
from app.services.payments import authorize_transfer as authorize_provider_transfer
from app.services.payments import reconcile_transfer
from pydantic import BaseModel, Field

router = APIRouter(prefix="/transactions", tags=["transactions"])


class TransferAuthorization(BaseModel):
    authorization_code: str = Field(min_length=4, max_length=12)


def _query(user: User, status_filter: str | None, destination_type: str | None,
           wallet_id, beneficiary_id, start_at, end_at, search: str | None):
    query = select(Transfer).where(Transfer.user_id == user.id)
    if status_filter:
        query = query.where(Transfer.status == status_filter)
    if destination_type:
        query = query.where(Transfer.destination_type == destination_type)
    if wallet_id:
        query = query.where(Transfer.wallet_id == wallet_id)
    if beneficiary_id:
        query = query.where(Transfer.beneficiary_id == beneficiary_id)
    if start_at:
        query = query.where(Transfer.created_at >= start_at)
    if end_at:
        query = query.where(Transfer.created_at < end_at)
    if search:
        query = query.where(Transfer.reference.ilike(f"%{search}%"))
    return query


def _filters(status_filter, destination_type, wallet_id, beneficiary_id,
             start_at, end_at, search):
    if any(value is not None and value.tzinfo is None for value in (start_at, end_at)):
        raise HTTPException(status_code=422, detail="Date filters must include a timezone")
    if start_at and end_at and start_at >= end_at:
        raise HTTPException(status_code=422, detail="start_at must be before end_at")
    return (status_filter, destination_type, wallet_id, beneficiary_id, start_at, end_at, search)


def _salary_transaction(row: SalaryPayment) -> TransactionResponse:
    return TransactionResponse(
        id=row.id,
        reference=row.transaction_reference,
        transaction_type="salary_received",
        destination_type="salary_account",
        amount_kobo=row.amount_kobo,
        available_kobo=None,
        status="success" if row.status == "confirmed" else "reversed",
        beneficiary_id=None,
        wallet_id=None,
        split_run_id=None,
        rule_id=None,
        provider_reference=row.transaction_reference,
        failure_reason=None,
        created_at=row.paid_at or row.created_at,
    )


@router.get("", response_model=list[TransactionResponse])
def list_transactions(
    status_filter: Literal["pending", "awaiting_authorization", "processing", "success", "failed", "reversed", "skipped"] | None = Query(default=None, alias="status"),
    destination_type: Literal["wallet", "beneficiary", "savings", "salary_account"] | None = None,
    wallet_id: uuid.UUID | None = None,
    beneficiary_id: uuid.UUID | None = None,
    start_at: datetime | None = None,
    end_at: datetime | None = None,
    search: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    filters = _filters(status_filter, destination_type, wallet_id, beneficiary_id, start_at, end_at, search)
    query = _query(user, *filters).order_by(Transfer.created_at.desc())
    rows = db.scalars(query).all()
    transactions = [
        TransactionResponse(
            id=row.id,
            reference=row.reference,
            transaction_type="wallet_allocation" if row.destination_type in ("wallet", "savings") else "beneficiary_transfer",
            destination_type=row.destination_type,
            amount_kobo=row.amount_kobo,
            available_kobo=row.available_kobo,
            status=row.status,
            beneficiary_id=row.beneficiary_id,
            wallet_id=row.wallet_id,
            split_run_id=row.split_run_id,
            rule_id=row.rule_id,
            provider_reference=row.provider_reference,
            failure_reason=row.failure_reason,
            created_at=row.created_at,
        )
        for row in rows
    ]
    salary_query = select(SalaryPayment).where(SalaryPayment.user_id == user.id)
    if status_filter:
        if status_filter == "success":
            salary_query = salary_query.where(SalaryPayment.status == "confirmed")
        elif status_filter == "reversed":
            salary_query = salary_query.where(SalaryPayment.status == "reversed")
        else:
            salary_query = salary_query.where(SalaryPayment.id.is_(None))
    if destination_type not in (None, "salary_account"):
        salary_query = salary_query.where(SalaryPayment.id.is_(None))
    if wallet_id or beneficiary_id:
        salary_query = salary_query.where(SalaryPayment.id.is_(None))
    if start_at:
        salary_query = salary_query.where(SalaryPayment.created_at >= start_at)
    if end_at:
        salary_query = salary_query.where(SalaryPayment.created_at < end_at)
    if search:
        salary_query = salary_query.where(SalaryPayment.transaction_reference.ilike(f"%{search}%"))
    transactions.extend(_salary_transaction(row) for row in db.scalars(salary_query).all())
    transactions.sort(key=lambda row: row.created_at, reverse=True)
    return transactions[offset : offset + limit]


@router.get("/statement.csv")
def download_csv_statement(
    start_at: datetime,
    end_at: datetime,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if start_at.tzinfo is None or end_at.tzinfo is None:
        raise HTTPException(status_code=422, detail="Date filters must include a timezone")
    if start_at >= end_at:
        raise HTTPException(status_code=422, detail="start_at must be before end_at")
    rows = db.scalars(
        _query(user, None, None, None, None, start_at, end_at, None)
        .order_by(Transfer.created_at.asc())
    ).all()
    salary_rows = db.scalars(
        select(SalaryPayment)
        .where(
            SalaryPayment.user_id == user.id,
            SalaryPayment.created_at >= start_at,
            SalaryPayment.created_at < end_at,
        )
        .order_by(SalaryPayment.created_at.asc())
    ).all()
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow([
        "date_time_utc", "reference", "type", "destination_type", "wallet_id",
        "beneficiary_id", "split_run_id", "rule_id", "amount_ngn", "amount_kobo",
        "available_kobo", "status", "provider_reference", "failure_reason",
    ])
    for row in rows:
        created = row.created_at.astimezone(timezone.utc).isoformat() if row.created_at else ""
        writer.writerow([
            created, row.reference,
            "wallet_allocation" if row.destination_type in ("wallet", "savings") else "beneficiary_transfer",
            row.destination_type, row.wallet_id or "", row.beneficiary_id or "",
            row.split_run_id, row.rule_id,
            f"{row.amount_kobo // 100}.{row.amount_kobo % 100:02d}", row.amount_kobo,
            row.available_kobo if row.available_kobo is not None else "",
            row.status, row.provider_reference or "", row.failure_reason or "",
        ])
    for row in salary_rows:
        created = (row.paid_at or row.created_at).astimezone(timezone.utc).isoformat()
        writer.writerow([
            created, row.transaction_reference, "salary_received", "salary_account",
            "", "", "", "", f"{row.amount_kobo // 100}.{row.amount_kobo % 100:02d}",
            row.amount_kobo, "", "success" if row.status == "confirmed" else "reversed",
            row.transaction_reference, "",
        ])
    content = io.BytesIO(output.getvalue().encode("utf-8-sig"))
    return StreamingResponse(
        content,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=paysplit-statement.csv"},
    )


@router.get("/{reference}", response_model=TransactionResponse)
def get_transaction(
    reference: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    row = db.scalar(
        select(Transfer).where(Transfer.reference == reference, Transfer.user_id == user.id)
    )
    if row is None:
        salary_payment = db.scalar(
            select(SalaryPayment).where(
                SalaryPayment.transaction_reference == reference,
                SalaryPayment.user_id == user.id,
            )
        )
        if salary_payment is None:
            raise HTTPException(status_code=404, detail="Transaction not found")
        return _salary_transaction(salary_payment)
    return TransactionResponse(
        id=row.id,
        reference=row.reference,
        transaction_type="wallet_allocation" if row.destination_type in ("wallet", "savings") else "beneficiary_transfer",
        destination_type=row.destination_type,
        amount_kobo=row.amount_kobo,
        available_kobo=row.available_kobo,
        status=row.status,
        beneficiary_id=row.beneficiary_id,
        wallet_id=row.wallet_id,
        split_run_id=row.split_run_id,
        rule_id=row.rule_id,
        provider_reference=row.provider_reference,
        failure_reason=row.failure_reason,
        created_at=row.created_at,
    )


@router.get("/{reference}/receipt", response_class=PlainTextResponse)
def download_receipt(
    reference: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    row = db.scalar(
        select(Transfer).where(Transfer.reference == reference, Transfer.user_id == user.id)
    )
    if row is None:
        salary_payment = db.scalar(
            select(SalaryPayment).where(
                SalaryPayment.transaction_reference == reference,
                SalaryPayment.user_id == user.id,
            )
        )
        if salary_payment is None:
            raise HTTPException(status_code=404, detail="Transaction not found")
        if salary_payment.status != "confirmed":
            raise HTTPException(status_code=409, detail="Receipt is available after the payment succeeds")
        account = db.scalar(
            select(SalaryAccount).where(SalaryAccount.id == salary_payment.salary_account_id)
        )
        receipt = (
            "PaySplit Salary Receipt\n"
            f"Reference: {salary_payment.transaction_reference}\n"
            f"Amount: NGN {salary_payment.amount_kobo // 100:,}.{salary_payment.amount_kobo % 100:02d}\n"
            f"Destination: {account.bank_name if account else 'PaySplit'} salary account\n"
            f"Date (UTC): {(salary_payment.paid_at or salary_payment.created_at).astimezone(timezone.utc).isoformat()}\n"
            f"Status: {'success' if salary_payment.status == 'confirmed' else 'reversed'}\n"
        )
        return PlainTextResponse(
            receipt,
            headers={"Content-Disposition": f'attachment; filename="receipt-{reference}.txt"'},
        )
    if row.status != "success":
        raise HTTPException(status_code=409, detail="Receipt is available after a transaction succeeds")
    destination = (
        f"Wallet {row.wallet_id}" if row.wallet_id else
        f"Beneficiary {row.beneficiary_id}" if row.beneficiary_id else
        "PaySplit savings"
    )
    created = row.created_at.astimezone(timezone.utc).isoformat() if row.created_at else ""
    receipt = (
        "PaySplit Transaction Receipt\n"
        f"Reference: {row.reference}\n"
        f"Type: {'Wallet allocation' if row.destination_type in ('wallet', 'savings') else 'Beneficiary transfer'}\n"
        f"Amount: NGN {row.amount_kobo // 100:,}.{row.amount_kobo % 100:02d}\n"
        f"Destination: {destination}\n"
        f"Date (UTC): {created}\n"
        f"Status: {row.status}\n"
    )
    return PlainTextResponse(
        receipt,
        headers={"Content-Disposition": f'attachment; filename="receipt-{row.reference}.txt"'},
    )


@router.post("/{reference}/reconcile", response_model=TransactionResponse)
def reconcile_transaction(
    reference: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    row = reconcile_transfer(db, user, reference)
    if row is None:
        raise HTTPException(status_code=404, detail="Transaction not found")
    return TransactionResponse(
        id=row.id, reference=row.reference,
        transaction_type="beneficiary_transfer", destination_type=row.destination_type,
        amount_kobo=row.amount_kobo, available_kobo=row.available_kobo, status=row.status,
        beneficiary_id=row.beneficiary_id, wallet_id=row.wallet_id,
        split_run_id=row.split_run_id, rule_id=row.rule_id,
        provider_reference=row.provider_reference, failure_reason=row.failure_reason,
        created_at=row.created_at,
    )


@router.post("/{reference}/authorize", response_model=TransactionResponse)
def authorize_transaction(
    reference: str,
    body: TransferAuthorization,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    row = authorize_provider_transfer(db, user, reference, body.authorization_code)
    if row is None:
        raise HTTPException(status_code=404, detail="Transaction not found")
    return TransactionResponse(
        id=row.id, reference=row.reference,
        transaction_type="beneficiary_transfer", destination_type=row.destination_type,
        amount_kobo=row.amount_kobo, available_kobo=row.available_kobo, status=row.status,
        beneficiary_id=row.beneficiary_id, wallet_id=row.wallet_id,
        split_run_id=row.split_run_id, rule_id=row.rule_id,
        provider_reference=row.provider_reference, failure_reason=row.failure_reason,
        created_at=row.created_at,
    )
