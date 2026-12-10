import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.models.refresh_token import RefreshToken
from app.models.user import User
from app.schemas.auth import (
    EmailRequest,
    LoginRequest,
    PasswordResetConfirm,
    PasswordResetRequest,
    RefreshRequest,
    SignupRequest,
    TokenResponse,
    UserResponse,
)
from app.security.passwords import DUMMY_HASH, hash_password, verify_password
from app.security.tokens import create_access_token
from app.security.refresh import (
    generate_refresh_token,
    hash_refresh_token,
    refresh_expiry,
)
from app.services.email import (
    EmailDeliveryError,
    send_password_reset_email,
    send_verification_email,
)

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
    if not settings.brevo_sender_email:
        raise HTTPException(status_code=503, detail="Email verification is not configured")
    raw_token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    user = User(
        email=body.email.lower(),
        password_hash=hash_password(body.password),
        full_name=body.full_name,
        first_name=body.first_name,
        last_name=body.last_name,
        email_verification_token_hash=hashlib.sha256(raw_token.encode()).hexdigest(),
        email_verification_expires_at=now + timedelta(hours=24),
        verification_sent_at=now,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Email already registered")
    db.refresh(user)
    try:
        send_verification_email(user.email, user.full_name, raw_token)
    except EmailDeliveryError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    return user

@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    stored_hash = user.password_hash if user else DUMMY_HASH
    password_ok = verify_password(body.password, stored_hash)

    if user is None or not password_ok:
        raise HTTPException(status_code=401, detail="Invalid email or password")
    if user.email_verified_at is None:
        raise HTTPException(status_code=403, detail="Verify your email before signing in")

    tokens = _issue_tokens(db, user.id)
    db.commit()
    return tokens


@router.get("/verify-email")
def verify_email(token: str, db: Session = Depends(get_db)):
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    user = db.scalar(
        select(User).where(User.email_verification_token_hash == token_hash).with_for_update()
    )
    now = datetime.now(timezone.utc)
    if user is None or user.email_verification_expires_at is None or user.email_verification_expires_at <= now:
        raise HTTPException(status_code=400, detail="Verification link is invalid or expired")
    user.email_verified_at = now
    user.email_verification_token_hash = None
    user.email_verification_expires_at = None
    db.commit()
    return {"message": "Email verified. You can now sign in."}


@router.post("/resend-verification", status_code=202)
def resend_verification(body: EmailRequest, db: Session = Depends(get_db)):
    user = db.scalar(
        select(User).where(User.email == body.email.lower()).with_for_update()
    )
    generic = {"message": "If the account needs verification, an email will be sent."}
    if user is None or user.email_verified_at is not None:
        return generic
    if not settings.brevo_sender_email:
        raise HTTPException(status_code=503, detail="Email verification is not configured")
    now = datetime.now(timezone.utc)
    if user.verification_sent_at and user.verification_sent_at > now - timedelta(seconds=60):
        return generic
    raw_token = secrets.token_urlsafe(32)
    user.email_verification_token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
    user.email_verification_expires_at = now + timedelta(hours=24)
    user.verification_sent_at = now
    db.commit()
    try:
        send_verification_email(user.email, user.full_name, raw_token)
    except EmailDeliveryError:
        raise HTTPException(status_code=503, detail="Verification email could not be sent")
    return generic


@router.post("/password-reset", status_code=202)
def request_password_reset(body: PasswordResetRequest, db: Session = Depends(get_db)):
    generic = {"message": "If the account can be reset, instructions will be sent."}
    user = db.scalar(
        select(User).where(User.email == body.email.lower()).with_for_update()
    )
    if user is None or user.email_verified_at is None:
        return generic
    if not settings.brevo_sender_email:
        return generic
    now = datetime.now(timezone.utc)
    if user.password_reset_sent_at and user.password_reset_sent_at > now - timedelta(seconds=60):
        return generic
    raw_token = secrets.token_urlsafe(32)
    user.password_reset_token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
    user.password_reset_expires_at = now + timedelta(minutes=30)
    user.password_reset_sent_at = now
    db.commit()
    try:
        send_password_reset_email(user.email, user.full_name, raw_token)
    except EmailDeliveryError:
        # Keep responses indistinguishable for registered and unknown addresses.
        pass
    return generic


@router.post("/password-reset/confirm")
def confirm_password_reset(body: PasswordResetConfirm, db: Session = Depends(get_db)):
    token_hash = hashlib.sha256(body.token.encode()).hexdigest()
    user = db.scalar(
        select(User).where(User.password_reset_token_hash == token_hash).with_for_update()
    )
    now = datetime.now(timezone.utc)
    if user is None or user.password_reset_expires_at is None or user.password_reset_expires_at <= now:
        raise HTTPException(status_code=400, detail="Password reset link is invalid or expired")
    user.password_hash = hash_password(body.new_password)
    user.password_reset_token_hash = None
    user.password_reset_expires_at = None
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    db.commit()
    return {"message": "Password reset. Sign in using your new password."}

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

    user = db.get(User, stored.user_id)
    if user is None or user.email_verified_at is None:
        stored.revoked_at = now
        db.commit()
        raise HTTPException(status_code=403, detail="Verify your email before signing in")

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
