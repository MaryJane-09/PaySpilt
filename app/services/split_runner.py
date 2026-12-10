import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.beneficiary import Beneficiary
from app.models.split_rule import SplitRule
from app.models.split_run import SplitRun
from app.models.transfer import Transfer
from app.models.user import User
from app.models.wallet import Wallet
from app.services import ledger
from app.services.split_engine import RuleInput, plan_split


class SplitError(Exception):
    pass


def user_accounts(db: Session, user_id):
    collection = ledger.get_or_create_account(
        db, f"user:{user_id}:collection", "user_collection", user_id
    )
    savings = ledger.get_or_create_account(
        db, f"user:{user_id}:savings", "user_wallet", user_id
    )
    transit = ledger.get_or_create_account(
        db, f"user:{user_id}:in_transit", "payout_in_transit", user_id
    )
    return collection, savings, transit


def _find_run(db: Session, user_id, cycle_key: str):
    return db.scalar(
        select(SplitRun).where(
            SplitRun.user_id == user_id, SplitRun.cycle_key == cycle_key
        )
    )


def execute_split(
    db: Session, user: User, income_kobo: int, cycle_key: str, trigger: str
):
    """Returns (run, created). Does NOT commit: the caller does."""
    if type(income_kobo) is not int or income_kobo <= 0:
        raise SplitError("Income must be a positive whole number of kobo")
    if user.kyc_status != "verified":
        raise SplitError("User verification is required before financial execution")

    db.execute(select(User.id).where(User.id == user.id).with_for_update())

    existing = _find_run(db, user.id, cycle_key)
    if existing is not None:
        return existing, False

    collection, savings, transit = user_accounts(db, user.id)
    if ledger.get_balance(db, collection.id) < income_kobo:
        raise SplitError("Income is more than the available balance")

    rules = db.scalars(
        select(SplitRule)
        .where(
            SplitRule.user_id == user.id,
            SplitRule.is_active.is_(True),
            SplitRule.deleted_at.is_(None),
        )
        .order_by(SplitRule.priority, SplitRule.created_at)
    ).all()
    if not rules:
        raise SplitError("There are no active split rules")

    live_beneficiaries = {
        b.id
        for b in db.scalars(
            select(Beneficiary).where(
                Beneficiary.user_id == user.id, Beneficiary.deleted_at.is_(None)
            )
        )
    }
    live_wallets = {
        w.id
        for w in db.scalars(
            select(Wallet).where(
                Wallet.user_id == user.id, Wallet.deleted_at.is_(None)
            )
        )
    }
    usable, orphaned = [], []
    for rule in rules:
        if (
            rule.destination_type == "beneficiary"
            and rule.beneficiary_id not in live_beneficiaries
        ):
            orphaned.append(rule)
        elif rule.destination_type == "wallet" and rule.wallet_id not in live_wallets:
            orphaned.append(rule)
        else:
            usable.append(rule)

    run = SplitRun(
        user_id=user.id, cycle_key=cycle_key, trigger=trigger, income_kobo=income_kobo
    )
    try:
        with db.begin_nested():
            db.add(run)
    except IntegrityError:
        existing = _find_run(db, user.id, cycle_key)
        if existing is not None:
            return existing, False
        raise

    inputs = [
        RuleInput(
            rule_id=str(r.id),
            rule_type=r.rule_type,
            priority=r.priority,
            amount=r.amount_kobo,
            basis_points=r.basis_points,
        )
        for r in usable
    ]
    allocations, remaining = plan_split(income_kobo, inputs)
    rules_by_id = {str(r.id): r for r in usable}

    for alloc in allocations:
        rule = rules_by_id[alloc.rule_id]
        transfer_id = uuid.uuid4()
        reference = f"ps_{transfer_id.hex}"
        transfer = Transfer(
            id=transfer_id,
            user_id=user.id,
            split_run_id=run.id,
            rule_id=rule.id,
            destination_type=rule.destination_type,
            beneficiary_id=rule.beneficiary_id,
            wallet_id=rule.wallet_id,
            amount_kobo=alloc.amount,
            available_kobo=alloc.available_kobo,
            reference=reference,
        )
        if alloc.status == "skipped":
            transfer.status = "skipped"
            transfer.failure_reason = (
                "Amount is zero"
                if alloc.amount <= 0
                else "Not enough left for this rule"
            )
        elif rule.destination_type in ("savings", "wallet"):
            destination = savings
            if rule.destination_type == "wallet":
                destination = ledger.get_or_create_account(
                    db, f"user:{user.id}:wallet:{rule.wallet_id}", "user_wallet", user.id
                )
            transfer.status = "success"
            ledger.post_transaction(
                db,
                f"savings:{reference}",
                "Moved to savings",
                [
                    (collection.id, "debit", alloc.amount),
                    (destination.id, "credit", alloc.amount),
                ],
            )
        else:
            transfer.status = "pending"
            ledger.post_transaction(
                db,
                f"reserve:{reference}",
                "Reserved for payout",
                [
                    (collection.id, "debit", alloc.amount),
                    (transit.id, "credit", alloc.amount),
                ],
            )
        db.add(transfer)

    for rule in orphaned:
        db.add(
            Transfer(
                user_id=user.id,
                split_run_id=run.id,
                rule_id=rule.id,
                destination_type=rule.destination_type,
                beneficiary_id=rule.beneficiary_id,
                wallet_id=rule.wallet_id,
                amount_kobo=0,
                status="skipped",
                failure_reason="Beneficiary no longer available",
                reference=f"ps_{uuid.uuid4().hex}",
            )
        )

    run.remaining_kobo = remaining
    statuses = [a.status for a in allocations]
    has_pending = any(
        r.destination_type == "beneficiary" and a.status == "allocated"
        for r, a in zip(usable, allocations)
    )
    has_success = any(
        r.destination_type in ("wallet", "savings") and a.status == "allocated"
        for r, a in zip(usable, allocations)
    )
    has_skips = any(s == "skipped" for s in statuses) or bool(orphaned)
    if has_pending:
        run.status = "pending"
    elif has_success and not has_skips:
        run.status = "successful"
    elif has_success:
        run.status = "partially_completed"
    else:
        run.status = "failed"

    db.flush()
    return run, True
