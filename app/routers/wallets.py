import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.user import User
from app.models.wallet import Wallet
from app.models.split_rule import SplitRule
from app.schemas.wallet import WalletCreate, WalletResponse, WalletUpdate
from app.schemas.split_rule import SplitRuleResponse
from app.security.deps import get_current_user
from app.models.ledger import LedgerAccount
from app.services import ledger
from app.models.transfer import Transfer

router = APIRouter(prefix="/wallets", tags=["wallets"])


def _owned(db: Session, wallet_id: uuid.UUID, user: User) -> Wallet:
    wallet = db.scalar(
        select(Wallet).where(
            Wallet.id == wallet_id,
            Wallet.user_id == user.id,
            Wallet.deleted_at.is_(None),
        )
    )
    if wallet is None:
        raise HTTPException(status_code=404, detail="Wallet not found")
    return wallet


def _response(db: Session, wallet: Wallet) -> WalletResponse:
    account = db.scalar(
        select(LedgerAccount).where(LedgerAccount.code == f"user:{wallet.user_id}:wallet:{wallet.id}")
    )
    balance = ledger.get_balance(db, account.id) if account else 0
    progress = None
    if wallet.target_kobo:
        progress = min(100, balance * 100 // wallet.target_kobo)
    return WalletResponse(
        id=wallet.id,
        name=wallet.name,
        category=wallet.category,
        target_kobo=wallet.target_kobo,
        description=wallet.description,
        currency=wallet.currency,
        created_at=wallet.created_at,
        balance_kobo=balance,
        target_progress_percent=progress,
    )


@router.post("", response_model=WalletResponse, status_code=201)
def create_wallet(
    body: WalletCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    wallet = Wallet(
        user_id=user.id,
        name=body.name.strip(),
        category=body.category,
        target_kobo=body.target_kobo,
        description=body.description.strip() if body.description else None,
    )
    db.add(wallet)
    db.commit()
    db.refresh(wallet)
    return _response(db, wallet)


@router.get("", response_model=list[WalletResponse])
def list_wallets(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    wallets = db.scalars(
        select(Wallet)
        .where(Wallet.user_id == user.id, Wallet.deleted_at.is_(None))
        .order_by(Wallet.created_at.desc())
    ).all()
    return [_response(db, wallet) for wallet in wallets]


@router.get("/{wallet_id}", response_model=WalletResponse)
def get_wallet(
    wallet_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    wallet = _owned(db, wallet_id, user)
    return _response(db, wallet)


@router.delete("/{wallet_id}", status_code=204)
def delete_wallet(
    wallet_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    wallet = _owned(db, wallet_id, user)
    account = db.scalar(
        select(LedgerAccount).where(
            LedgerAccount.code == f"user:{wallet.user_id}:wallet:{wallet.id}"
        )
    )
    if account and ledger.get_balance(db, account.id) != 0:
        raise HTTPException(status_code=409, detail="Move the Wallet balance before deleting it")
    pending = db.scalar(
        select(Transfer.id).where(
            Transfer.wallet_id == wallet.id,
            Transfer.user_id == user.id,
            Transfer.status.in_(("pending", "processing", "awaiting_authorization")),
        ).limit(1)
    )
    if pending:
        raise HTTPException(status_code=409, detail="Resolve pending Wallet activity before deleting it")
    rule = db.scalar(
        select(SplitRule).where(
            SplitRule.user_id == user.id,
            SplitRule.wallet_id == wallet.id,
            SplitRule.deleted_at.is_(None),
        )
    )
    if rule:
        rule.is_active = False
        rule.deleted_at = datetime.now(timezone.utc)
    wallet.deleted_at = datetime.now(timezone.utc)
    db.commit()


@router.patch("/{wallet_id}", response_model=WalletResponse)
def update_wallet(
    wallet_id: uuid.UUID,
    body: WalletUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    wallet = _owned(db, wallet_id, user)
    for field, value in body.model_dump(exclude_unset=True).items():
        if field == "name" and value is not None:
            value = value.strip()
        if field == "description" and value is not None:
            value = value.strip()
        setattr(wallet, field, value)
    db.commit()
    db.refresh(wallet)
    return _response(db, wallet)


@router.get("/{wallet_id}/split-rule", response_model=SplitRuleResponse | None)
def get_wallet_split_rule(
    wallet_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _owned(db, wallet_id, user)
    return db.scalar(
        select(SplitRule).where(
            SplitRule.user_id == user.id,
            SplitRule.wallet_id == wallet_id,
            SplitRule.deleted_at.is_(None),
        )
    )
