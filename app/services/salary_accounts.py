import hmac
import uuid
from datetime import datetime
from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.salary_account import SalaryAccount
from app.models.salary_payment import SalaryPayment
from app.models.user import User
from app.services import bytid, ledger, monnify
from app.services.split_runner import SplitError, execute_split


def _masked_id(raw: str) -> str:
    return f"{raw[:3]}{'*' * (len(raw) - 6)}{raw[-3:]}"


def provision_account(
    db: Session, user: User, id_type: str, id_number: str
) -> tuple[SalaryAccount, bool]:
    account = db.scalar(
        select(SalaryAccount).where(SalaryAccount.user_id == user.id).with_for_update()
    )
    newly_created = False
    if account is not None and account.status == "active":
        return account, False

    expected_type = "bvn" if user.bytid_verified_id_type == "bvn_igree" else user.bytid_verified_id_type
    if user.kyc_status != "verified" or not user.bytid_kyc_request_id:
        raise ValueError("Complete BYTID identity and liveness verification first")
    if expected_type != id_type:
        raise ValueError("Use the same identifier type verified through BYTID")
    masked = user.bytid_verified_id_masked or ""
    if not masked or "*" not in masked or not hmac.compare_digest(
        _masked_id(id_number), masked
    ):
        raise ValueError("This identifier does not match the verified BYTID record")
    if not user.first_name or not user.last_name:
        raise ValueError("First and last name are required for identity matching")
    bytid.verify_identifier_for_account_provisioning(
        id_type=id_type,
        id_number=id_number,
        first_name=user.first_name,
        last_name=user.last_name,
        expected_masked_id=masked,
    )

    account_reference = f"PS_{user.id.hex}"
    if account is None:
        account = SalaryAccount(
            user_id=user.id,
            account_reference=account_reference,
            status="pending",
        )
        db.add(account)
        try:
            db.commit()
            newly_created = True
        except IntegrityError:
            db.rollback()
            account = db.scalar(
                select(SalaryAccount).where(SalaryAccount.user_id == user.id).with_for_update()
            )
            if account and account.status == "active":
                return account, False
            if account is None:
                raise

    provider_result = None
    if not newly_created and account.status == "pending":
        try:
            provider_result = monnify.get_reserved_account(account.account_reference)
        except monnify.ProviderError:
            # An unresolved existing reference must not be submitted again.
            raise
    if provider_result is None:
        if account.status == "failed":
            account.status = "pending"
            db.commit()
        try:
            provider_result = monnify.create_reserved_account(
                account_reference=account.account_reference,
                account_name=user.full_name,
                customer_name=user.full_name,
                customer_email=user.email,
                id_type=id_type,
                id_number=id_number,
            )
        except monnify.ProviderError:
            account.status = "failed"
            db.commit()
            raise
    accounts = provider_result.get("accounts") or []
    primary = accounts[0] if accounts else None
    if str(provider_result.get("status", "")).upper() != "ACTIVE" or not primary:
        account.status = "pending"
        db.commit()
        return account, True
    account.account_number = str(primary.get("accountNumber", "")) or None
    account.account_name = str(primary.get("accountName") or provider_result.get("accountName") or "") or None
    account.bank_name = str(primary.get("bankName", "")) or None
    account.bank_code = str(primary.get("bankCode", "")) or None
    account.provider_reservation_reference = provider_result.get("reservationReference")
    account.status = "active"
    db.commit()
    db.refresh(account)
    return account, True


def process_confirmed_collection_payment(
    db: Session, *, event_data: dict
) -> tuple[SalaryPayment | None, uuid.UUID | None, bool]:
    product = event_data.get("product") or {}
    account_reference = product.get("reference")
    transaction_reference = event_data.get("transactionReference")
    payment_reference = event_data.get("paymentReference")
    destination = event_data.get("destinationAccountInformation") or {}
    if product.get("type") != "RESERVED_ACCOUNT" or not account_reference or not transaction_reference:
        return None, None, False

    salary_account = db.scalar(
        select(SalaryAccount)
        .where(
            SalaryAccount.account_reference == str(account_reference),
            SalaryAccount.status == "active",
        )
        .with_for_update()
    )
    if salary_account is None or str(destination.get("accountNumber", "")) != salary_account.account_number:
        return None, None, False

    existing = db.scalar(
        select(SalaryPayment).where(
            SalaryPayment.transaction_reference == str(transaction_reference)
        )
    )
    if existing is not None:
        return existing, None, False

    # Never trust webhook payload status/amount alone: retrieve Monnify's
    # authoritative transaction state before crediting the salary ledger.
    provider_payment = monnify.verify_collection_transaction(str(transaction_reference))
    if provider_payment.get("paymentStatus") != "PAID":
        return None, None, False
    currency = provider_payment.get("currencyCode") or provider_payment.get("currency")
    if currency != "NGN":
        return None, None, False
    try:
        naira = Decimal(str(provider_payment.get("amountPaid")))
        kobo_decimal = naira * 100
        if not naira.is_finite() or naira <= 0 or kobo_decimal != kobo_decimal.to_integral_value():
            return None, None, False
        amount_kobo = int(kobo_decimal)
    except (InvalidOperation, TypeError, ValueError):
        return None, None, False
    try:
        webhook_kobo = Decimal(str(event_data.get("amountPaid"))) * 100
        if webhook_kobo != webhook_kobo.to_integral_value() or int(webhook_kobo) != amount_kobo:
            return None, None, False
    except (InvalidOperation, TypeError, ValueError):
        return None, None, False

    confirmed_transaction_reference = str(
        provider_payment.get("transactionReference") or transaction_reference
    )
    if confirmed_transaction_reference != str(transaction_reference):
        return None, None, False
    if payment_reference and provider_payment.get("paymentReference") not in (None, payment_reference):
        return None, None, False
    paid_at = None
    if provider_payment.get("paidOn"):
        try:
            paid_at = datetime.fromisoformat(
                str(provider_payment["paidOn"]).replace("Z", "+00:00")
            )
        except ValueError:
            paid_at = None

    payment = SalaryPayment(
        user_id=salary_account.user_id,
        salary_account_id=salary_account.id,
        transaction_reference=confirmed_transaction_reference,
        payment_reference=str(provider_payment.get("paymentReference") or payment_reference or "") or None,
        amount_kobo=amount_kobo,
        status="confirmed",
        paid_at=paid_at,
    )
    db.add(payment)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        existing = db.scalar(
            select(SalaryPayment).where(
                SalaryPayment.transaction_reference == confirmed_transaction_reference
            )
        )
        return existing, None, False

    user = db.get(User, salary_account.user_id)
    collection = ledger.get_or_create_account(
        db, f"user:{salary_account.user_id}:collection", "user_collection", salary_account.user_id
    )
    external = ledger.get_or_create_account(db, "external", "external")
    ledger.post_transaction(
        db,
        f"salary:{confirmed_transaction_reference}",
        "Confirmed salary received",
        [(external.id, "debit", amount_kobo), (collection.id, "credit", amount_kobo)],
    )
    run_id = None
    try:
        run, created = execute_split(
            db,
            user,
            amount_kobo,
            f"salary:{confirmed_transaction_reference}",
            "auto",
        )
        if created:
            run_id = run.id
    except SplitError:
        # Keep the confirmed salary in the collection account when no active
        # rule or current eligibility is available.
        pass
    db.commit()
    return payment, run_id, True


def salary_account_response(account: SalaryAccount | None) -> dict:
    if account is None:
        return {"status": "not_provisioned"}
    return {
        "status": account.status,
        "account_reference": account.account_reference,
        "account_name": account.account_name,
        "account_number": account.account_number,
        "bank_name": account.bank_name,
        "currency": "NGN",
        "created_at": account.created_at,
    }
