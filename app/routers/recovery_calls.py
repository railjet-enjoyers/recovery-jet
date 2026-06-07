from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import RecoveryCall
from app.schemas.recovery_call import RecoveryCallCreate, RecoveryCallRead

router = APIRouter(prefix="/recovery-calls", tags=["recovery_calls"])


@router.get("", response_model=list[RecoveryCallRead])
def list_recovery_calls(db: Session = Depends(get_db)) -> list[RecoveryCall]:
    return list(db.scalars(select(RecoveryCall)).all())


@router.get("/{recovery_call_id}", response_model=RecoveryCallRead)
def get_recovery_call(
    recovery_call_id: int, db: Session = Depends(get_db)
) -> RecoveryCall:
    obj = db.get(RecoveryCall, recovery_call_id)
    if obj is None:
        raise HTTPException(status_code=404, detail="Recovery call not found")
    return obj


@router.post("", response_model=RecoveryCallRead, status_code=201)
def create_recovery_call(
    payload: RecoveryCallCreate, db: Session = Depends(get_db)
) -> RecoveryCall:
    obj = RecoveryCall(**payload.model_dump())
    db.add(obj)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=400, detail="Invalid recovery call data"
        ) from exc
    db.refresh(obj)
    return obj
