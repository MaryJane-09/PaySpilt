import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.split_run import SplitRun
from app.models.transfer import Transfer
from app.models.user import User
from app.schemas.split_run import RunNowRequest, SplitRunResponse
from app.security.deps import get_current_user
from app.services import ledger
from app.services.split_runner import SplitError, execute_split, user_accounts
from app.services.payments import dispatch_run

router = APIRouter(prefix="/split-runs", tags=["split-runs"])


def _response(db: Session, run: SplitRun) -> SplitRunResponse:
    allocations = db.scalars(
        select(Transfer).where(Transfer.split_run_id == run.id).order_by(Transfer.created_at)
    ).all()
    return SplitRunResponse(
        id=run.id,
        cycle_key=run.cycle_key,
        trigger=run.trigger,
        income_kobo=run.income_kobo,
        remaining_kobo=run.remaining_kobo,
        status=run.status,
        created_at=run.created_at,
        allocations=allocations,
    )


@router.post("/run-now", response_model=SplitRunResponse)
def run_now(
    body: RunNowRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if user.kyc_status != "verified":
        raise HTTPException(status_code=403, detail="Complete verification before running a split")
    db.execute(select(User.id).where(User.id == user.id).with_for_update())
    cycle_key = f"manual:{body.idempotency_key}"
    prior = db.scalar(
        select(SplitRun).where(SplitRun.user_id == user.id, SplitRun.cycle_key == cycle_key)
    )
    if prior is not None:
        return _response(db, prior)
    collection, _, _ = user_accounts(db, user.id)
    available = ledger.get_balance(db, collection.id)
    if available <= 0:
        raise HTTPException(status_code=409, detail="No salary funds are available to split")
    try:
        run, _created = execute_split(
            db,
            user,
            available,
            cycle_key,
            "manual",
        )
        db.commit()
    except SplitError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc))
    dispatch_run(db, run.id)
    return _response(db, run)


@router.get("", response_model=list[SplitRunResponse])
def list_split_runs(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    runs = db.scalars(
        select(SplitRun).where(SplitRun.user_id == user.id).order_by(SplitRun.created_at.desc())
    ).all()
    return [_response(db, run) for run in runs]


@router.get("/{run_id}", response_model=SplitRunResponse)
def get_split_run(
    run_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    run = db.scalar(select(SplitRun).where(SplitRun.id == run_id, SplitRun.user_id == user.id))
    if run is None:
        raise HTTPException(status_code=404, detail="Split execution not found")
    return _response(db, run)
