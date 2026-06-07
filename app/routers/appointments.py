from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import Appointment, Customer
from app.routers.fonio import _place_next_recovery_call
from app.schemas.appointment import (
    AppointmentCreate,
    AppointmentRead,
    AppointmentUpdate,
)
from app.scoring import rank_candidates

router = APIRouter(prefix="/appointments", tags=["appointments"])


class CandidateRead(BaseModel):
    customer_id: int
    customer_name: str
    current_appointment_id: int
    score: float
    used_model: bool
    explanation: str
    contributions: dict[str, float]
    features: dict[str, float]


@router.get("", response_model=list[AppointmentRead])
def list_appointments(db: Session = Depends(get_db)) -> list[Appointment]:
    return list(db.scalars(select(Appointment)).all())


@router.get("/{appointment_id}", response_model=AppointmentRead)
def get_appointment(appointment_id: int, db: Session = Depends(get_db)) -> Appointment:
    obj = db.get(Appointment, appointment_id)
    if obj is None:
        raise HTTPException(status_code=404, detail="Appointment not found")
    return obj


@router.post("", response_model=AppointmentRead, status_code=201)
def create_appointment(
    payload: AppointmentCreate, db: Session = Depends(get_db)
) -> Appointment:
    obj = Appointment(**payload.model_dump())
    db.add(obj)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail="Invalid appointment data") from exc
    db.refresh(obj)
    return obj


@router.patch("/{appointment_id}", response_model=AppointmentRead)
def update_appointment(
    appointment_id: int,
    payload: AppointmentUpdate,
    db: Session = Depends(get_db),
) -> Appointment:
    obj = db.get(Appointment, appointment_id)
    if obj is None:
        raise HTTPException(status_code=404, detail="Appointment not found")

    was_cancelled = obj.cancelled
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(obj, field, value)

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail="Invalid appointment data") from exc
    db.refresh(obj)

    # Fresh cancellation -> kick off recovery right away by calling the best
    # candidate for the freed slot. Best-effort: the cancellation is already
    # committed above, so a failure to dial (e.g. Fonio misconfigured) must not
    # roll it back or fail the request.
    if settings.fonio_auto_retry and obj.cancelled and not was_cancelled:
        try:
            _place_next_recovery_call(obj, db)
        except Exception:  # noqa: BLE001 — never fail the cancel on a dial error
            db.rollback()

    return obj


@router.get("/{appointment_id}/candidates", response_model=list[CandidateRead])
def list_candidates(
    appointment_id: int, db: Session = Depends(get_db)
) -> list[CandidateRead]:
    """Rank waitlist candidates for the freed slot, best first."""
    offered = db.get(Appointment, appointment_id)
    if offered is None:
        raise HTTPException(status_code=404, detail="Appointment not found")

    customers = list(db.scalars(select(Customer)).all())
    ranked = rank_candidates(offered, customers)
    return [
        CandidateRead(
            customer_id=r.customer.id,
            customer_name=r.customer.name,
            current_appointment_id=r.current_appointment.id,
            score=r.score,
            used_model=r.used_model,
            explanation=r.explanation,
            contributions=r.contributions,
            features=r.features,
        )
        for r in ranked
    ]
