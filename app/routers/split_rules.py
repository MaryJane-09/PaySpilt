import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.beneficiary import Beneficiary
from app.models.split_rule import SplitRule
from app.models.user import User
from app.models.wallet import Wallet
from app.schemas.split_rule import SplitRuleCreate, SplitRuleResponse, SplitRuleUpdate
from app.security.deps import get_current_user

router = APIRouter(prefix="/split-rules", tags=["split-rules"])


def _lock_user(db: Session, user: User) -> None:
    db.execute(select(User.id).where(User.id == user.id).with_for_update())


def _owned(db: Session, rule_id: uuid.UUID, user: User) -> SplitRule:
    rule = db.scalar(
        select(SplitRule).where(
            SplitRule.id == rule_id,
            SplitRule.user_id == user.id,
            SplitRule.deleted_at.is_(None),
        )
    )
    if rule is None:
        raise HTTPException(status_code=404, detail="Split rule not found")
    return rule


def _other_percentage_total(db: Session, user: User, exclude_id=None) -> int:
    query = select(func.coalesce(func.sum(SplitRule.basis_points), 0)).where(
        SplitRule.user_id == user.id,
        SplitRule.rule_type == "percentage",
        SplitRule.is_active.is_(True),
        SplitRule.deleted_at.is_(None),
    )
    if exclude_id is not None:
        query = query.where(SplitRule.id != exclude_id)
    return int(db.scalar(query))


@router.post("", response_model=SplitRuleResponse, status_code=201)
def create_rule(
    body: SplitRuleCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _lock_user(db, user)
    if body.destination_type == "beneficiary":
        owned = db.scalar(
            select(Beneficiary.id).where(
                Beneficiary.id == body.beneficiary_id,
                Beneficiary.user_id == user.id,
                Beneficiary.deleted_at.is_(None),
            )
        )
        if owned is None:
            raise HTTPException(status_code=404, detail="Beneficiary not found")
    elif body.destination_type == "wallet":
        owned = db.scalar(
            select(Wallet.id).where(
                Wallet.id == body.wallet_id,
                Wallet.user_id == user.id,
                Wallet.deleted_at.is_(None),
            )
        )
        if owned is None:
            raise HTTPException(status_code=404, detail="Wallet not found")
    if body.rule_type == "percentage":
        if _other_percentage_total(db, user) + body.basis_points > 10000:
            raise HTTPException(status_code=422, detail="Percentage rules exceed 100%")

    if body.is_active and user.kyc_status != "verified":
        raise HTTPException(status_code=403, detail="Complete verification before activating rules")
    rule = SplitRule(user_id=user.id, **body.model_dump())
    db.add(rule)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Destination already has a split rule")
    db.refresh(rule)
    return rule


@router.get("", response_model=list[SplitRuleResponse])
def list_rules(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return db.scalars(
        select(SplitRule)
        .where(SplitRule.user_id == user.id, SplitRule.deleted_at.is_(None))
        .order_by(SplitRule.priority, SplitRule.created_at)
    ).all()


@router.get("/{rule_id}", response_model=SplitRuleResponse)
def get_rule(
    rule_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return _owned(db, rule_id, user)


@router.patch("/{rule_id}", response_model=SplitRuleResponse)
def update_rule(
    rule_id: uuid.UUID,
    body: SplitRuleUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _lock_user(db, user)
    rule = _owned(db, rule_id, user)
    changes = body.model_dump(exclude_unset=True)
    if "name" in changes and changes["name"] is None:
        raise HTTPException(status_code=422, detail="name cannot be null")
    if "rule_type" in changes and changes["rule_type"] is None:
        raise HTTPException(status_code=422, detail="rule_type cannot be null")
    if changes.get("is_active") is True and user.kyc_status != "verified":
        raise HTTPException(status_code=403, detail="Complete verification before activating rules")

    next_type = changes.pop("rule_type", rule.rule_type)
    if next_type == "fixed":
        if "basis_points" in changes and changes["basis_points"] is not None:
            raise HTTPException(status_code=422, detail="A fixed rule has no basis_points")
        if "amount_kobo" in changes and changes["amount_kobo"] is None:
            raise HTTPException(status_code=422, detail="A fixed rule needs amount_kobo")
        if next_type != rule.rule_type and "amount_kobo" not in changes:
            raise HTTPException(status_code=422, detail="Provide amount_kobo when changing to fixed")
        if next_type != rule.rule_type:
            rule.basis_points = None
    else:
        if "amount_kobo" in changes and changes["amount_kobo"] is not None:
            raise HTTPException(status_code=422, detail="A percentage rule has no amount_kobo")
        if "basis_points" in changes and changes["basis_points"] is None:
            raise HTTPException(status_code=422, detail="A percentage rule needs basis_points")
        if next_type != rule.rule_type and "basis_points" not in changes:
            raise HTTPException(status_code=422, detail="Provide basis_points when changing to percentage")
        if next_type != rule.rule_type:
            rule.amount_kobo = None

    for field in ("priority", "is_active", "amount_kobo", "basis_points"):
        if field in changes and changes[field] is None:
            raise HTTPException(status_code=422, detail=f"{field} cannot be null")

    rule.rule_type = next_type
    for field, value in changes.items():
        setattr(rule, field, value)

    if rule.rule_type == "percentage" and rule.is_active:
        if _other_percentage_total(db, user, rule.id) + rule.basis_points > 10000:
            db.rollback()
            raise HTTPException(status_code=422, detail="Percentage rules exceed 100%")

    db.commit()
    db.refresh(rule)
    return rule


@router.delete("/{rule_id}", status_code=204)
def delete_rule(
    rule_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    rule = _owned(db, rule_id, user)
    rule.deleted_at = datetime.now(timezone.utc)
    rule.is_active = False
    db.commit()
