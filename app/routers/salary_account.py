from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.salary_account import SalaryAccount
from app.models.user import User
from app.schemas.salary_account import SalaryAccountProvisionRequest, SalaryAccountResponse
from app.security.deps import get_current_user
from app.services import monnify
from app.services import bytid
from app.services.salary_accounts import provision_account, salary_account_response

router = APIRouter(prefix="/salary-account", tags=["salary-account"])


def _owned_account(db: Session, user: User) -> SalaryAccount | None:
    return db.scalar(select(SalaryAccount).where(SalaryAccount.user_id == user.id))


@router.get("", response_model=SalaryAccountResponse)
def get_salary_account(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    return salary_account_response(_owned_account(db, user))


@router.post("/provision", response_model=SalaryAccountResponse)
def provision_salary_account(
    body: SalaryAccountProvisionRequest,
    response: Response,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    # The raw identifier exists only for this request and provider call. It is
    # never assigned to a model, persisted, or included in a response.
    identifier = body.id_number.get_secret_value()
    try:
        account, _created = provision_account(db, user, body.id_type, identifier)
    except ValueError as exc:
        raise HTTPException(status_code=403 if "verification" in str(exc).lower() else 422, detail=str(exc))
    except bytid.BytidUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except bytid.BytidError as exc:
        raise HTTPException(status_code=422, detail="BYTID could not match this identifier to the verified identity")
    except monnify.ProviderUnavailable:
        response.status_code = 202
        existing = _owned_account(db, user)
        return salary_account_response(existing)
    except monnify.ProviderError as exc:
        raise HTTPException(status_code=502, detail="Monnify could not provision this salary account; check details and retry")
    if account.status == "pending":
        response.status_code = 202
    return salary_account_response(account)
