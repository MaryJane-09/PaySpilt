import json
import hashlib
import hmac
import time

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import select

from app.config import settings
from app.db import SessionLocal
from app.models.transfer import Transfer
from app.models.user import User
from app.services import bytid
from app.services import monnify
from app.services.payments import reconcile_transfer
from app.services.salary_accounts import process_confirmed_collection_payment
from app.services.payments import dispatch_run

router = APIRouter(prefix="/webhooks", tags=["webhooks"])


def _valid_bytid_signature(raw_body: bytes, header: str | None) -> bool:
    secret = settings.bytid_webhook_secret
    if not secret or not header:
        return False
    parts = {}
    for item in header.split(","):
        if "=" in item:
            key, value = item.split("=", 1)
            parts[key.strip()] = value.strip()
    try:
        timestamp = int(parts["t"])
        supplied = parts["v1"]
    except (KeyError, ValueError):
        return False
    if abs(time.time() - timestamp) > 300:
        return False
    expected = hmac.new(
        secret.encode(), str(timestamp).encode() + b"." + raw_body, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, supplied)


@router.post("/bytid", status_code=202)
async def bytid_webhook(request: Request):
    if not settings.bytid_webhook_secret:
        raise HTTPException(status_code=503, detail="BYTID_WEBHOOK_SECRET is not configured")
    raw = await request.body()
    if not _valid_bytid_signature(raw, request.headers.get("bytid-signature")):
        raise HTTPException(status_code=401, detail="Invalid Bytid webhook signature")
    try:
        event = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise HTTPException(status_code=400, detail="Invalid webhook payload")
    if not isinstance(event, dict) or event.get("type") != "kyc.completed":
        return {"received": True, "processed": False}
    event_id = request.headers.get("bytid-event-id") or event.get("id")
    data = event.get("data") or {}
    request_id = data.get("id")
    if not event_id or not request_id or event.get("environment") != "sandbox":
        raise HTTPException(status_code=400, detail="Invalid Bytid KYC event")
    with SessionLocal() as db:
        user = db.scalar(
            select(User).where(User.bytid_kyc_request_id == str(request_id)).with_for_update()
        )
        if user is None:
            return {"received": True, "processed": False}
        if user.bytid_kyc_event_id == str(event_id):
            return {"received": True, "processed": False}
        try:
            result = bytid.get_kyc_request(str(request_id))
        except bytid.BytidUnavailable as exc:
            raise HTTPException(status_code=503, detail=str(exc))
        except bytid.BytidError as exc:
            raise HTTPException(status_code=502, detail=str(exc))
        bytid.sync_user_status(user, result)
        user.bytid_kyc_event_id = str(event_id)
        db.commit()
    return {"received": True, "processed": True}


@router.post("/monnify", status_code=202)
async def monnify_webhook(request: Request):
    # This assessment build is sandbox-only. Production Monnify requests must
    # carry the documented signature; sandbox currently omits it.
    try:
        monnify._ensure_sandbox()
    except monnify.ProviderError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    raw = await request.body()
    signature = request.headers.get("monnify-signature")
    if signature and not monnify.verify_webhook_signature(raw, signature):
        raise HTTPException(status_code=401, detail="Invalid Monnify signature")
    try:
        event = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise HTTPException(status_code=400, detail="Invalid webhook payload")
    if not isinstance(event, dict):
        raise HTTPException(status_code=400, detail="Invalid webhook payload")
    data = event.get("eventData") or event.get("data") or {}
    reference = data.get("reference") or data.get("transactionReference")
    if event.get("eventType") == "SUCCESSFUL_TRANSACTION":
        product = data.get("product") or {}
        if product.get("type") != "RESERVED_ACCOUNT":
            return {"received": True, "processed": False}
        try:
            with SessionLocal() as db:
                payment, run_id, created = process_confirmed_collection_payment(
                    db, event_data=data
                )
                if run_id is not None:
                    dispatch_run(db, run_id)
                return {
                    "received": True,
                    "processed": bool(payment),
                    "duplicate": bool(payment) and not created,
                }
        except monnify.ProviderUnavailable as exc:
            raise HTTPException(status_code=503, detail=str(exc))
        except monnify.ProviderError as exc:
            raise HTTPException(status_code=502, detail=str(exc))
    if not reference:
        return {"received": True, "processed": False}

    with SessionLocal() as db:
        transfer = db.scalar(select(Transfer).where(Transfer.reference == str(reference)))
        if transfer is None:
            return {"received": True, "processed": False}
        user = db.get(User, transfer.user_id)
        if user is None:
            return {"received": True, "processed": False}
        reconcile_transfer(db, user, transfer.reference)
    return {"received": True, "processed": True}
