from sqlalchemy import select

from app.db import SessionLocal
from app.models import User
from app.models.beneficiary import Beneficiary
from app.models.split_rule import SplitRule

EMAIL = "user@example.com"

with SessionLocal() as db:
    user = db.scalar(select(User).where(User.email == EMAIL))
    beneficiary = db.scalar(
        select(Beneficiary).where(
            Beneficiary.user_id == user.id, Beneficiary.deleted_at.is_(None)
        )
    )
    already = db.scalar(select(SplitRule).where(SplitRule.user_id == user.id))
    if already:
        print("This user already has rules. Nothing added.")
    elif beneficiary is None:
        print("This user has no beneficiary. Create one first.")
    else:
        db.add_all([
            SplitRule(user_id=user.id, destination_type="beneficiary",
                      beneficiary_id=beneficiary.id, rule_type="percentage",
                      basis_points=1000, priority=1),
            SplitRule(user_id=user.id, destination_type="beneficiary",
                      beneficiary_id=beneficiary.id, rule_type="fixed",
                      amount_kobo=10_000_000, priority=2),
            SplitRule(user_id=user.id, destination_type="savings",
                      rule_type="fixed", amount_kobo=20_000_000, priority=3),
        ])
        db.commit()
        print("Added 3 rules.")