from sqlalchemy import select

from app.db import SessionLocal
from app.models import User
from app.models.transfer import Transfer
from app.services import ledger
from app.services.split_runner import execute_split, user_accounts

EMAIL = "user@example.com"

with SessionLocal() as db:
    user = db.scalar(select(User).where(User.email == EMAIL))
    collection, savings, transit = user_accounts(db, user.id)
    external = ledger.get_or_create_account(db, "external", "external")
    ledger.post_transaction(
        db, f"smoke:{user.id}:salary", "Test salary",
        [(external.id, "debit", 60_000_000), (collection.id, "credit", 60_000_000)],
    )

    run, created = execute_split(db, user, 60_000_000, "smoke-cycle", "manual")
    print("created:", created)
    for t in db.scalars(select(Transfer).where(Transfer.split_run_id == run.id)):
        print(t.destination_type, t.amount_kobo, t.status, t.failure_reason)

    run2, created2 = execute_split(db, user, 60_000_000, "smoke-cycle", "manual")
    print("second created:", created2, "same run:", run2.id == run.id)

    print("collection:", ledger.get_balance(db, collection.id))
    print("in transit:", ledger.get_balance(db, transit.id))
    print("savings:", ledger.get_balance(db, savings.id))
    print("reconciles:", ledger.reconcile(db))

    db.rollback()