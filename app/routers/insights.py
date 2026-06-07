from datetime import datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Appointment, RecoveryCall
from app.models.enums import RecoveryResult

router = APIRouter(prefix="/insights", tags=["insights"])

TIMEZONE = ZoneInfo("Europe/Vienna")

Period = Literal["week", "month", "year"]


def _minutes(appt: Appointment) -> int:
    return int((appt.end_time - appt.start_time).total_seconds() // 60)


def _period_range(period: Period) -> tuple[datetime, datetime]:
    """Return the [start, end) datetimes for the requested period around now."""
    now = datetime.now(TIMEZONE)
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if period == "week":
        start = day - timedelta(days=now.weekday())  # Monday of this week
        return start, start + timedelta(days=7)
    if period == "month":
        start = day.replace(day=1)
        end = (start + timedelta(days=32)).replace(day=1)
        return start, end
    # year
    start = day.replace(month=1, day=1)
    return start, start.replace(year=start.year + 1)


@router.get("", response_model=dict)
def get_insights(
    db: Session = Depends(get_db),
    period: Period = Query("month", description="week | month | year"),
) -> dict:
    """Aggregate KPIs for the insights panel, restricted to the given period.

    All figures are derived live from the appointment + recovery_call tables, so
    they reflect the current demo state (including freshly recovered slots).
    """
    start, end = _period_range(period)
    appointments = list(
        db.scalars(
            select(Appointment).where(
                Appointment.start_time >= start, Appointment.start_time < end
            )
        ).all()
    )
    calls = list(
        db.scalars(
            select(RecoveryCall).where(
                RecoveryCall.start_time >= start, RecoveryCall.start_time < end
            )
        ).all()
    )

    appointments_total = len(appointments)
    appointments_cancelled = sum(1 for a in appointments if a.cancelled)
    recovery_in_progress = sum(1 for a in appointments if a.recovering)

    # A slot counts as recovered once a call for it was accepted. minutes_saved is
    # the summed duration of those recovered slots (time that would otherwise be
    # lost to the cancellation).
    accepted_appt_ids = {
        c.appointment_id for c in calls if c.result is RecoveryResult.accepted
    }
    appt_by_id = {a.id: a for a in appointments}
    slots_recovered = len(accepted_appt_ids)
    minutes_saved = sum(
        _minutes(appt_by_id[aid]) for aid in accepted_appt_ids if aid in appt_by_id
    )

    calls_by_result = {r.value: 0 for r in RecoveryResult}
    for c in calls:
        calls_by_result[c.result.value] += 1
    calls_total = len(calls)
    accepted = calls_by_result[RecoveryResult.accepted.value]
    acceptance_rate = round(accepted / calls_total, 3) if calls_total else 0.0

    return {
        "appointments_total": appointments_total,
        "appointments_cancelled": appointments_cancelled,
        "recovery_in_progress": recovery_in_progress,
        "slots_recovered": slots_recovered,
        "minutes_saved": minutes_saved,
        "calls_total": calls_total,
        "calls_by_result": calls_by_result,
        "acceptance_rate": acceptance_rate,
        "period": period,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
    }
