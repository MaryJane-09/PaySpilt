import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.beneficiary import Beneficiary
from app.models.split_rule import SplitRule
from app.models.user import User
from app.schemas.beneficiary import (
    BeneficiaryCreate,
    BeneficiaryResponse,
    BeneficiaryUpdate,
)
from app.schemas.split_rule import SplitRuleResponse
from app.security.deps import get_current_user
from app.services import monnify

router = APIRouter(prefix="/beneficiaries", tags=["beneficiaries"])


def _owned(db: Session, beneficiary_id: uuid.UUID, user: User) -> Beneficiary:
    found = db.scalar(
        select(Beneficiary).where(
            Beneficiary.id == beneficiary_id,
            Beneficiary.user_id == user.id,
            Beneficiary.deleted_at.is_(None),
        )
    )
    if found is None:
        raise HTTPException(status_code=404, detail="Beneficiary not found")
    return found


@router.post("", response_model=BeneficiaryResponse, status_code=201)
def create_beneficiary(
    body: BeneficiaryCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        account_name = monnify.validate_account(body.account_number, body.bank_code)
    except monnify.ProviderUnavailable:
        raise HTTPException(status_code=502, detail="Account verification is unavailable")
    except monnify.ProviderError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    beneficiary = Beneficiary(
        user_id=user.id,
        label=body.label.strip(),
        category=body.category,
        bank_code=body.bank_code,
        account_number=body.account_number,
        account_name=account_name,
        narration=body.narration.strip() if body.narration else None,
    )
    db.add(beneficiary)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Beneficiary already saved")
    db.refresh(beneficiary)
    return beneficiary


@router.get("", response_model=list[BeneficiaryResponse])
def list_beneficiaries(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    return db.scalars(
        select(Beneficiary)
        .where(Beneficiary.user_id == user.id, Beneficiary.deleted_at.is_(None))
        .order_by(Beneficiary.created_at.desc())
    ).all()


@router.get("/{beneficiary_id}", response_model=BeneficiaryResponse)
def get_beneficiary(
    beneficiary_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return _owned(db, beneficiary_id, user)


@router.patch("/{beneficiary_id}", response_model=BeneficiaryResponse)
def update_beneficiary(
    beneficiary_id: uuid.UUID,
    body: BeneficiaryUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    beneficiary = _owned(db, beneficiary_id, user)
    beneficiary.label = body.label.strip()
    db.commit()
    db.refresh(beneficiary)
    return beneficiary


@router.delete("/{beneficiary_id}", status_code=204)
def delete_beneficiary(
    beneficiary_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    beneficiary = _owned(db, beneficiary_id, user)
    beneficiary.deleted_at = datetime.now(timezone.utc)
    db.commit()


@router.get("/{beneficiary_id}/split-rule", response_model=SplitRuleResponse | None)
def get_beneficiary_split_rule(
    beneficiary_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _owned(db, beneficiary_id, user)
    return db.scalar(
        select(SplitRule).where(
            SplitRule.user_id == user.id,
            SplitRule.beneficiary_id == beneficiary_id,
            SplitRule.deleted_at.is_(None),
        )
    )
