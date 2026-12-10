import re
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.user import User
from app.schemas.auth import UserResponse
from app.security.deps import get_current_user
from app.services import bytid

router = APIRouter(prefix="/users", tags=["users"])


class ProfileUpdate(BaseModel):
    country_code: str | None = Field(default=None, min_length=2, max_length=2)
    phone_number: str | None = Field(default=None, min_length=7, max_length=32)
    expected_salary_day: int | None = Field(default=None, ge=1, le=31)

    @field_validator("country_code")
    @classmethod
    def normalize_country(cls, value: str | None) -> str | None:
        if value is None:
            return value
        value = value.upper()
        if not value.isalpha():
            raise ValueError("Country code must contain two letters")
        return value

    @field_validator("phone_number")
    @classmethod
    def validate_phone(cls, value: str | None) -> str | None:
        if value is None:
            return value
        cleaned = re.sub(r"[\s()-]", "", value)
        if not re.fullmatch(r"\+?[0-9]{7,15}", cleaned):
            raise ValueError("Enter a valid international phone number")
        return cleaned


@router.get("/me", response_model=UserResponse)
def read_me(current_user: User = Depends(get_current_user)):
    return current_user


@router.post("/me/kyc/bytid", status_code=201)
def start_bytid_kyc(
    db: Session = Depends(get_db), current_user: User = Depends(get_current_user)
):
    if current_user.country_code != "NG":
        raise HTTPException(status_code=422, detail="Bytid KYC is configured for Nigeria only")
    if current_user.kyc_status == "verified":
        raise HTTPException(status_code=409, detail="Your identity is already verified")
    if current_user.bytid_kyc_request_id and current_user.kyc_status == "pending":
        raise HTTPException(status_code=409, detail="A verification is already in progress")
    reference = f"user:{current_user.id}:{int(datetime.now(timezone.utc).timestamp())}"
    try:
        request_data = bytid.create_kyc_request(
            reference=reference,
            customer_name=current_user.full_name,
            customer_email=current_user.email,
        )
    except bytid.BytidUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except bytid.BytidError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    current_user.bytid_kyc_request_id = request_data["id"]
    current_user.bytid_kyc_event_id = None
    current_user.bytid_verified_id_masked = None
    current_user.bytid_verified_id_type = None
    current_user.kyc_status = "pending"
    db.commit()
    return {
        "provider": "bytid",
        "request_id": request_data["id"],
        "status": "pending",
        "verification_url": request_data["url"],
        "expires_at": request_data.get("expires_at"),
    }


@router.get("/me/kyc/bytid")
def get_bytid_kyc_status(
    db: Session = Depends(get_db), current_user: User = Depends(get_current_user)
):
    if not current_user.bytid_kyc_request_id:
        return {"provider": "bytid", "status": "not_started"}
    try:
        result = bytid.get_kyc_request(current_user.bytid_kyc_request_id)
    except bytid.BytidUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except bytid.BytidError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    bytid.sync_user_status(current_user, result)
    db.commit()
    return {
        "provider": "bytid",
        "request_id": current_user.bytid_kyc_request_id,
        "status": current_user.kyc_status,
        "provider_status": result.get("status"),
        "outcome": result.get("outcome"),
    }


@router.patch("/me/profile", response_model=UserResponse)
def update_profile(
    body: ProfileUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(current_user, field, value)
    if current_user.expected_salary_day and not current_user.country_code:
        raise HTTPException(status_code=422, detail="Set your country before salary preferences")
    db.commit()
    db.refresh(current_user)
    return current_user
