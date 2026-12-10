from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.beneficiary import Beneficiary
from app.models.ledger import LedgerAccount
from app.models.split_run import SplitRun
from app.models.transfer import Transfer
from app.models.user import User
from app.services import ledger, monnify

_PENDING = {"PENDING", "AWAITING_PROCESSING", "IN_PROGRESS"}
_SUCCESS = {"SUCCESS", "COMPLETED"}
_FAILURE = {"FAILED", "EXPIRED"}


def _run_accounts(db: Session, transfer: Transfer):
    collection = ledger.get_or_create_account(
        db, f"user:{transfer.user_id}:collection", "user_collection", transfer.user_id
    )
    transit = ledger.get_or_create_account(
        db, f"user:{transfer.user_id}:in_transit", "payout_in_transit", transfer.user_id
    )
    external = ledger.get_or_create_account(db, "external", "external")
    return collection, transit, external


def _refresh_run(db: Session, run_id) -> None:
    run = db.scalar(select(SplitRun).where(SplitRun.id == run_id).with_for_update())
    transfers = db.scalars(select(Transfer).where(Transfer.split_run_id == run_id)).all()
    committed_statuses = {"success", "pending", "processing", "awaiting_authorization"}
    committed = sum(t.amount_kobo for t in transfers if t.status in committed_statuses)
    run.remaining_kobo = max(0, run.income_kobo - committed)
    statuses = [t.status for t in transfers]
    if any(s in {"pending", "processing", "awaiting_authorization"} for s in statuses):
        run.status = "pending"
    elif statuses and all(s == "success" for s in statuses):
        run.status = "successful"
    elif any(s == "success" for s in statuses):
        run.status = "partially_completed"
    else:
        run.status = "failed"


def _apply_status(db: Session, transfer: Transfer, provider_result: dict) -> None:
    provider_status = str(provider_result.get("status", "")).upper()
    previous = transfer.status
    collection, transit, external = _run_accounts(db, transfer)
    if provider_result.get("transactionReference"):
        transfer.provider_reference = str(provider_result["transactionReference"])

    if provider_status in _SUCCESS:
        if previous in {"success", "reversed"}:
            return
        ledger.post_transaction(
            db,
            f"payout-complete:{transfer.reference}",
            "Beneficiary payout completed",
            [(transit.id, "debit", transfer.amount_kobo), (external.id, "credit", transfer.amount_kobo)],
        )
        transfer.status = "success"
        transfer.failure_reason = None
    elif provider_status in _FAILURE:
        if previous in {"success", "reversed", "failed", "skipped"}:
            return
        ledger.post_transaction(
            db,
            f"payout-release:{transfer.reference}",
            "Failed payout returned to salary balance",
            [(transit.id, "debit", transfer.amount_kobo), (collection.id, "credit", transfer.amount_kobo)],
        )
        transfer.status = "failed"
        transfer.failure_reason = str(provider_result.get("transactionDescription") or provider_result.get("message") or provider_status)[:255]
    elif provider_status == "REVERSED":
        if previous == "success":
            ledger.post_transaction(
                db,
                f"payout-reversal:{transfer.reference}",
                "Reversed payout returned to salary balance",
                [(external.id, "debit", transfer.amount_kobo), (collection.id, "credit", transfer.amount_kobo)],
            )
        elif previous not in {"reversed", "failed", "skipped"}:
            ledger.post_transaction(
                db,
                f"payout-release:{transfer.reference}",
                "Reversed payout reservation released",
                [(transit.id, "debit", transfer.amount_kobo), (collection.id, "credit", transfer.amount_kobo)],
            )
        transfer.status = "reversed"
        transfer.failure_reason = "Provider reported a reversed payout"
    elif provider_status == "PENDING_AUTHORIZATION":
        transfer.status = "awaiting_authorization"
    elif provider_status in _PENDING:
        transfer.status = "processing"
    else:
        # Unknown provider states remain reserved until a later status check.
        transfer.status = "processing"
        transfer.failure_reason = f"Unmapped provider state: {provider_status or 'unknown'}"[:255]

    _refresh_run(db, transfer.split_run_id)
    db.commit()


def dispatch_run(db: Session, run_id) -> None:
    """Submit newly reserved beneficiary transfers; never resubmit uncertain ones."""
    transfers = db.scalars(
        select(Transfer)
        .where(
            Transfer.split_run_id == run_id,
            Transfer.destination_type == "beneficiary",
            Transfer.status == "pending",
        )
        .order_by(Transfer.created_at)
    ).all()
    for transfer in transfers:
        beneficiary = db.scalar(
            select(Beneficiary).where(
                Beneficiary.id == transfer.beneficiary_id,
                Beneficiary.user_id == transfer.user_id,
                Beneficiary.deleted_at.is_(None),
            )
        )
        if beneficiary is None:
            _apply_status(db, transfer, {"status": "FAILED", "message": "Beneficiary is unavailable"})
            continue
        transfer.status = "processing"
        transfer.failure_reason = None
        db.commit()  # Persist attempt marker before any network call.
        try:
            result = monnify.initiate_transfer(
                reference=transfer.reference,
                amount_kobo=transfer.amount_kobo,
                bank_code=beneficiary.bank_code,
                account_number=beneficiary.account_number,
                account_name=beneficiary.account_name,
                narration=beneficiary.narration or f"PaySplit {transfer.reference[-16:]}",
            )
        except monnify.ProviderError as exc:
            # A definite provider rejection did not create a payout.
            _apply_status(db, transfer, {"status": "FAILED", "message": str(exc)})
            continue
        except monnify.ProviderUnavailable:
            transfer.failure_reason = "Provider outcome is uncertain; reconcile before retrying"
            db.commit()
            continue
        _apply_status(db, transfer, result)


def reconcile_transfer(db: Session, user: User, reference: str) -> Transfer | None:
    transfer = db.scalar(
        select(Transfer)
        .where(Transfer.reference == reference, Transfer.user_id == user.id)
        .with_for_update()
    )
    if transfer is None:
        return None
    if transfer.status not in {"processing", "pending", "awaiting_authorization"}:
        return transfer
    try:
        result = monnify.get_transfer_status(transfer.reference)
    except monnify.ProviderError:
        # A not-found or provider error is not sufficient evidence that the
        # original attempt did not reach the payment rail.
        return transfer
    _apply_status(db, transfer, result)
    db.refresh(transfer)
    return transfer


def authorize_transfer(db: Session, user: User, reference: str, code: str) -> Transfer | None:
    transfer = db.scalar(
        select(Transfer)
        .where(Transfer.reference == reference, Transfer.user_id == user.id)
        .with_for_update()
    )
    if transfer is None:
        return None
    if transfer.status != "awaiting_authorization":
        return transfer
    try:
        result = monnify.authorize_transfer(transfer.reference, code)
    except monnify.ProviderUnavailable:
        transfer.failure_reason = "Authorization response is uncertain; reconcile before retrying"
        db.commit()
        return transfer
    except monnify.ProviderError as exc:
        transfer.failure_reason = str(exc)[:255]
        db.commit()
        return transfer
    _apply_status(db, transfer, result)
    db.refresh(transfer)
    return transfer
