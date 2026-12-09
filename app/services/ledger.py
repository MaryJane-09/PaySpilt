from sqlalchemy import case, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.ledger import LedgerAccount, LedgerEntry, LedgerTransaction


class LedgerError(Exception):
    pass


def _signed_amount():
    return case(
        (LedgerEntry.direction == "credit", LedgerEntry.amount),
        else_=-LedgerEntry.amount,
    )


def get_or_create_account(
    db: Session, code: str, account_type: str, owner_user_id=None
) -> LedgerAccount:
    query = select(LedgerAccount).where(LedgerAccount.code == code)
    account = db.scalar(query)
    if account is not None:
        return account
    try:
        with db.begin_nested():
            account = LedgerAccount(
                code=code, account_type=account_type, owner_user_id=owner_user_id
            )
            db.add(account)
    except IntegrityError:
        account = db.scalar(query)
    return account


def post_transaction(
    db: Session, reference: str, description: str, entries: list[tuple]
):
    """entries: a list of (account_id, 'debit' or 'credit', amount in kobo).
    Returns (transaction, created). Does NOT commit: the caller does."""
    if len(entries) < 2:
        raise LedgerError("A transaction needs at least two entries")
    for _, direction, amount in entries:
        if direction not in ("debit", "credit"):
            raise LedgerError("Direction must be 'debit' or 'credit'")
        if type(amount) is not int or amount <= 0:
            raise LedgerError("Amounts must be positive whole numbers of kobo")

    debits = sum(a for _, d, a in entries if d == "debit")
    credits = sum(a for _, d, a in entries if d == "credit")
    if debits != credits:
        raise LedgerError(f"Unbalanced: debits {debits} != credits {credits}")

    query = select(LedgerTransaction).where(LedgerTransaction.reference == reference)
    existing = db.scalar(query)
    if existing is not None:
        return existing, False

    txn = LedgerTransaction(reference=reference, description=description)
    try:
        with db.begin_nested():
            db.add(txn)
            db.flush()
            for account_id, direction, amount in entries:
                db.add(
                    LedgerEntry(
                        transaction_id=txn.id,
                        account_id=account_id,
                        direction=direction,
                        amount=amount,
                    )
                )
    except IntegrityError:
        existing = db.scalar(query)
        if existing is not None:
            return existing, False
        raise
    return txn, True


def get_balance(db: Session, account_id: int) -> int:
    total = db.scalar(
        select(func.coalesce(func.sum(_signed_amount()), 0)).where(
            LedgerEntry.account_id == account_id
        )
    )
    return int(total)


def reconcile(db: Session) -> bool:
    total = db.scalar(select(func.coalesce(func.sum(_signed_amount()), 0)))
    return int(total) == 0