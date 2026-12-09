from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.user import User
from app.schemas.auth import SignupRequest, UserResponse
from app.security.passwords import hash_password

from sqlalchemy import select

from app.schemas.auth import LoginRequest, TokenResponse
from app.security.passwords import DUMMY_HASH, verify_password
from app.security.tokens import create_access_token

from app.models.refresh_token import RefreshToken
from app.security.refresh import (
    generate_refresh_token,
    hash_refresh_token,
    refresh_expiry,
)

from datetime import datetime, timezone
from sqlalchemy import update
from app.schemas.auth import RefreshRequest

router = APIRouter(prefix="/auth", tags=["auth"])

def _issue_tokens(db: Session, user_id) -> TokenResponse:
    raw_refresh = generate_refresh_token()
    db.add(
        RefreshToken(
            user_id=user_id,
            token_hash=hash_refresh_token(raw_refresh),
            expires_at=refresh_expiry(),
        )
    )
    db.commit()
    return TokenResponse(
        access_token=create_access_token(str(user_id)),
        refresh_token=raw_refresh,
    )

@router.post("/signup", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def signup(body: SignupRequest, db: Session = Depends(get_db)):
    user = User(
        email=body.email.lower(),
        password_hash=hash_password(body.password),
        full_name=body.full_name.strip(),
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Email already registered")
    db.refresh(user)
    return user

@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    stored_hash = user.password_hash if user else DUMMY_HASH
    password_ok = verify_password(body.password, stored_hash)

    if user is None or not password_ok:
        raise HTTPException(status_code=401, detail="Invalid email or password")

    tokens = _issue_tokens(db, user.id)
    db.commit()
    return tokens

@router.post("/refresh", response_model=TokenResponse)
def refresh(body: RefreshRequest, db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    stored = db.scalar(
        select(RefreshToken)
        .where(RefreshToken.token_hash == hash_refresh_token(body.refresh_token))
        .with_for_update()
    )
    if stored is None:
        raise HTTPException(status_code=401, detail="Invalid refresh token")

    if stored.revoked_at is not None:
        db.execute(
            update(RefreshToken)
            .where(
                RefreshToken.user_id == stored.user_id,
                RefreshToken.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        db.commit()
        raise HTTPException(status_code=401, detail="Invalid refresh token")

    if stored.expires_at <= now:
        raise HTTPException(status_code=401, detail="Invalid refresh token")

    stored.revoked_at = now
    tokens = _issue_tokens(db, stored.user_id)
    db.commit()
    return tokens


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(body: RefreshRequest, db: Session = Depends(get_db)):
    stored = db.scalar(
        select(RefreshToken).where(
            RefreshToken.token_hash == hash_refresh_token(body.refresh_token),
            RefreshToken.revoked_at.is_(None),
        )
    )
    if stored is not None:
        stored.revoked_at = datetime.now(timezone.utc)
        db.commit()
