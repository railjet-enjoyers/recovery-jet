import json
import urllib.error
import urllib.request
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import Appointment, Customer, RecoveryCall
from app.models.enums import CallDirection, RecoveryResult
from app.schemas.fonio import FonioCallResult, OutboundCallRequest
from app.scoring import (
    has_any_attempt,
    has_unsuccessful_attempt,
    rank_candidates,
)

router = APIRouter(prefix="/webhooks/fonio", tags=["fonio"])

# Outbound call triggering lives under its own prefix (the webhook router is
# scoped to /webhooks/fonio for inbound results).
calls_router = APIRouter(prefix="/fonio", tags=["fonio"])

# German weekday names, indexed by datetime.weekday() (Monday=0).
_GERMAN_WEEKDAYS = (
    "Montag",
    "Dienstag",
    "Mittwoch",
    "Donnerstag",
    "Freitag",
    "Samstag",
    "Sonntag",
)


# Map Fonio's free-form status / outcome strings onto our RecoveryResult enum.
_STATUS_MAP: dict[str, RecoveryResult] = {
    "accepted": RecoveryResult.accepted,
    "confirmed": RecoveryResult.accepted,
    "denied": RecoveryResult.denied,
    "declined": RecoveryResult.denied,
    "rejected": RecoveryResult.denied,
    "no-answer": RecoveryResult.not_answered,
    "no_answer": RecoveryResult.not_answered,
    "noanswer": RecoveryResult.not_answered,
    "not_answered": RecoveryResult.not_answered,
    "missed": RecoveryResult.not_answered,
    "hung-up": RecoveryResult.hung_up,
    "hung_up": RecoveryResult.hung_up,
    "hungup": RecoveryResult.hung_up,
    "voicemail": RecoveryResult.voicemail,
    "voice_mail": RecoveryResult.voicemail,
}


def _map_result(payload: FonioCallResult) -> RecoveryResult:
    """Derive a RecoveryResult from the explicit accepted flag or status string."""
    if payload.accepted is True:
        return RecoveryResult.accepted
    if payload.accepted is False:
        return RecoveryResult.denied

    status = (payload.resolved_status() or "").strip().lower()
    return _STATUS_MAP.get(status, RecoveryResult.not_answered)


def _verify_secret(authorization: str | None) -> None:
    """Reject the call unless it carries our shared webhook secret.

    Skipped entirely if no secret is configured (e.g. local dev).
    """
    expected = settings.fonio_webhook_secret
    if not expected:
        return
    if authorization != f"Bearer {expected}":
        raise HTTPException(status_code=401, detail="Invalid webhook signature")


def _normalize_number(number: str) -> str:
    """Reduce a phone number to digits (plus a leading +) so values that differ
    only in spaces / dashes / parentheses still compare equal."""
    cleaned = "".join(ch for ch in number if ch.isdigit() or ch == "+")
    return cleaned.lstrip("0") if not cleaned.startswith("+") else cleaned


def _resolve_customer(payload: FonioCallResult, db: Session) -> Customer:
    """Find the patient the call reached, by echoed id or (mainly) phone number."""
    customer_id = payload.resolved_customer_id()
    if customer_id is not None:
        customer = db.get(Customer, customer_id)
        if customer is not None:
            return customer

    phone = payload.resolved_phone_number()
    if not phone:
        raise HTTPException(
            status_code=422,
            detail="Payload has neither customer_id nor phone_number",
        )

    target = _normalize_number(phone)
    customers = db.scalars(
        select(Customer).where(Customer.phone_number.is_not(None))
    ).all()
    matches = [c for c in customers if _normalize_number(c.phone_number or "") == target]
    if not matches:
        raise HTTPException(
            status_code=404, detail=f"No customer found for number {phone}"
        )
    if len(matches) > 1:
        raise HTTPException(
            status_code=409,
            detail=f"Multiple customers share number {phone}; cannot correlate",
        )
    return matches[0]


def _resolve_episode(
    payload: FonioCallResult, customer: Customer, db: Session
) -> Appointment:
    """Find the freed slot this call was about (the recovery "episode").

    Recovery calls are anchored on the freed slot, not the candidate's own
    appointment, so the episode key is consistent across every attempt: skipping
    already-tried candidates, picking the callback agent, and turning the slot
    green on accept all hinge on it. We resolve it via the echoed
    `offered_appointment_id`, then fall back to an explicit `appointment_id`, and
    finally to any slot currently flagged `recovering`.
    """
    offered_id = payload.context.offered_appointment_id
    if offered_id is not None:
        appt = db.get(Appointment, offered_id)
        if appt is None:
            raise HTTPException(status_code=404, detail="Offered slot not found")
        return appt

    explicit_id = payload.resolved_appointment_id()
    if explicit_id is not None:
        appt = db.get(Appointment, explicit_id)
        if appt is None:
            raise HTTPException(status_code=404, detail="Appointment not found")
        return appt

    recovering = db.scalars(
        select(Appointment).where(Appointment.recovering.is_(True))
    ).all()
    if len(recovering) == 1:
        return recovering[0]
    if len(recovering) > 1:
        raise HTTPException(
            status_code=409,
            detail="Multiple slots are recovering; need offered_appointment_id",
        )
    raise HTTPException(
        status_code=404, detail="Could not determine which slot the call was about"
    )


def _find_pending_call(payload: FonioCallResult, db: Session) -> RecoveryCall | None:
    """Locate the row we created when placing this call, via the echoed id."""
    rc_id = payload.context.recovery_call_id
    if rc_id is None:
        return None
    return db.get(RecoveryCall, rc_id)


@router.post("/call-result", response_model=dict, status_code=201)
def receive_call_result(
    payload: FonioCallResult,
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
) -> dict:
    _verify_secret(authorization)

    result = _map_result(payload)

    # Preferred path: this is the async result for a call we placed, so we echoed
    # our recovery_call_id in the context and just update that row in place.
    call = _find_pending_call(payload, db)
    if call is not None:
        customer = call.customer
        episode = call.appointment
        call.result = result
        if payload.started_at is not None:
            call.start_time = payload.started_at
        call.end_time = payload.ended_at
        call.transcript = payload.transcript
        call.summary = payload.resolved_summary()
    else:
        # Fallback: no echoed id (legacy / inbound). Correlate by ids or phone and
        # record a fresh row.
        customer = _resolve_customer(payload, db)
        episode = _resolve_episode(payload, customer, db)
        call = RecoveryCall(
            result=result,
            direction=CallDirection.outgoing,
            start_time=payload.started_at or datetime.now(timezone.utc),
            end_time=payload.ended_at,
            transcript=payload.transcript,
            summary=payload.resolved_summary(),
            appointment_id=episode.id,
            customer_id=customer.id,
        )
        db.add(call)

    # The attempt is over, so the freed slot is no longer actively on a call.
    episode.recovering = False
    if result is RecoveryResult.accepted:
        # The candidate took the earlier slot. Reassign the freed slot to them so
        # it shows as a regular booking in their name, and vacate their own later
        # appointment (which becomes a new opening to recover next).
        episode.customer_id = customer.id
        episode.cancelled = False
        own_id = payload.resolved_appointment_id()
        if own_id is not None and own_id != episode.id:
            own = db.get(Appointment, own_id)
            if own is not None:
                own.cancelled = True
                own.recovering = False

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail="Invalid call result data") from exc

    db.refresh(call)
    response = {
        "status": "ok",
        "recovery_call_id": call.id,
        "result": result.value,
        "appointment_id": episode.id,
        "customer_id": customer.id,
    }

    # No yes yet and the slot is still free: automatically move on to the next-best
    # candidate. Each auto-placed call produces its own result webhook, so this
    # chains down the ranking (call -> result -> next call) until someone accepts
    # or the waitlist is exhausted. A failure here (e.g. Fonio misconfigured) must
    # not undo the result we just recorded, so it's best-effort.
    if (
        settings.fonio_auto_retry
        and result is not RecoveryResult.accepted
        and episode.cancelled
    ):
        try:
            nxt = _place_next_recovery_call(episode, db)
            response["next_call"] = (
                {"status": "placed", "candidate": nxt["candidate"]}
                if nxt is not None
                else {"status": "exhausted"}
            )
        except Exception as exc:  # noqa: BLE001 — never fail the webhook on retry
            db.rollback()
            response["next_call"] = {"status": "error", "detail": str(exc)}

    return response


def _fmt_date(dt: datetime) -> str:
    return dt.strftime("%d.%m.%Y")


def _fmt_time(dt: datetime) -> str:
    return dt.strftime("%H:%M")


def _weekday(dt: datetime) -> str:
    return _GERMAN_WEEKDAYS[dt.weekday()]


def _build_context(
    customer: Customer,
    current: Appointment,
    offered: Appointment,
    *,
    slot_taken: bool = False,
    recovery_call_id: int | None = None,
) -> dict:
    """Assemble the agent context. `current` is the patient's existing (later)
    appointment; `offered` is the freed earlier slot we want them to take.

    `recovery_call_id` is the id of the row we pre-created for this call; Fonio
    echoes it back on the result webhook so we can update that exact row.

    When `slot_taken` is set this is a courtesy call-back telling a patient that
    the earlier slot they couldn't be reached about has meanwhile been given away
    ("schon vergeben"), so the agent should not offer it any more.
    """
    return {
        "name": customer.name,
        "recovery_call_id": recovery_call_id,
        "appointment_id": current.id,
        "customer_id": customer.id,
        "offered_appointment_id": offered.id,
        "slotTaken": slot_taken,
        "initAppointmentDate": _fmt_date(current.start_time),
        "initAppointmentDayOfWeek": _weekday(current.start_time),
        "initAppointmentStartTime": _fmt_time(current.start_time),
        "cancelledAppointmentDate": _fmt_date(offered.start_time),
        "cancelledAppointmentDayOfWeek": _weekday(offered.start_time),
        "cancelledAppointmentStartTime": _fmt_time(offered.start_time),
    }


def _select_agent(
    customer: Customer, appointment_id: int, *, slot_taken: bool = False
) -> tuple[str, str, str]:
    """Pick (agentId, fromNumber, role) for an outbound call.

    Three roles, matching the three configured agents:
    - "taken": the slot is already gone, this is a courtesy "schon vergeben"
      call-back (slot_taken=True). Falls back to the callback, then reschedule
      agent if no dedicated taken agent is configured.
    - "retry": a prior attempt for this slot at the same patient didn't reach a
      decision (no-answer / voicemail / hung-up) and the slot is still free.
      Falls back to the reschedule agent.
    - "reschedule": the first / standard call offering the earlier slot.
    """
    if slot_taken:
        agent_id = (
            settings.fonio_agent_id
        )
        from_number = (
            settings.fonio_from_number
        )
        return agent_id, from_number, "taken"
    if has_unsuccessful_attempt(customer, appointment_id):
        agent_id = settings.fonio_callback_agent_id or settings.fonio_agent_id
        from_number = settings.fonio_callback_from_number or settings.fonio_from_number
        return agent_id, from_number, "retry"
    return settings.fonio_agent_id, settings.fonio_from_number, "reschedule"


def _place_outbound_call(
    *,
    customer: Customer,
    current: Appointment,
    offered: Appointment,
    to_number: str,
    dry_run: bool,
    db: Session,
    slot_taken: bool = False,
    mark_recovering: bool = True,
) -> dict:
    """Build the Fonio request, mark the slot recovering, and place the call."""
    # Agent choice keys on the episode (the freed slot), since that's where every
    # attempt for this recovery is recorded.
    agent_id, from_number, agent_role = _select_agent(
        customer, offered.id, slot_taken=slot_taken
    )

    # A real call needs the API key plus a sender number and an agent; without any
    # of them Fonio silently won't dial. Fail loudly *before* touching the DB so we
    # don't strand the slot as "recovering" with no call placed. Dry runs skip this.
    if not dry_run:
        missing = [
            name
            for name, value in (
                ("FONIO_API_KEY", settings.fonio_api_key),
                ("FONIO_FROM_NUMBER", from_number),
                ("FONIO_AGENT_ID", agent_id),
            )
            if not (value or "").strip()
        ]
        if missing:
            raise HTTPException(
                status_code=503,
                detail=f"Fonio not configured: set {', '.join(missing)} in .env",
            )

    # Pre-create the recovery-call row so we can hand Fonio our own id in the
    # context. The result arrives asynchronously on /call-result and updates THIS
    # row (matched via the echoed recovery_call_id) instead of inserting a new one.
    # `not_answered` is the placeholder outcome until that webhook lands. Dry runs
    # don't actually dial, so they don't create a row.
    pending_call: RecoveryCall | None = None
    if not dry_run:
        pending_call = RecoveryCall(
            result=RecoveryResult.not_answered,
            direction=CallDirection.outgoing,
            start_time=datetime.now(timezone.utc),
            appointment_id=offered.id,
            customer_id=customer.id,
        )
        db.add(pending_call)
        db.flush()  # assign pending_call.id before it goes into the context

    body = {
        "fromNumber": from_number,
        "toNumber": to_number,
        "agentId": agent_id,
        "context": _build_context(
            customer,
            current,
            offered,
            slot_taken=slot_taken,
            recovery_call_id=pending_call.id if pending_call else None,
        ),
    }

    # The freed slot is what pulses in the UI and anchors the episode, so mark it
    # (not the candidate's own appointment) as actively recovering. The "schon
    # vergeben" courtesy call doesn't recover anything, so skip the flag.
    if mark_recovering:
        offered.recovering = True
    if mark_recovering or pending_call is not None:
        db.commit()

    if dry_run:
        return {"status": "dry_run", "request": body, "agent_role": agent_role}

    # Config already validated above (before any DB writes).
    request = urllib.request.Request(
        settings.fonio_api_url,
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {settings.fonio_api_key}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as resp:
            raw = resp.read().decode("utf-8")
            fonio_response = json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")
        raise HTTPException(
            status_code=502,
            detail=f"Fonio call failed ({exc.code}): {detail}",
        ) from exc
    except urllib.error.URLError as exc:
        raise HTTPException(
            status_code=502, detail=f"Could not reach Fonio: {exc.reason}"
        ) from exc

    return {
        "status": "ok",
        "appointment_id": current.id,
        "to_number": to_number,
        "agent_id": agent_id,
        "agent_role": agent_role,
        "fonio_response": fonio_response,
    }


def _place_next_recovery_call(offered: Appointment, db: Session) -> dict | None:
    """Call the next not-yet-contacted candidate for the freed slot.

    Walks the ranking, skipping anyone already contacted about this slot (every
    attempt is anchored on the freed slot) and anyone we can't reach by phone.
    Returns the call result (with candidate info) or None if nobody is left —
    which is how the auto-retry chain terminates once the waitlist is exhausted.
    """
    customers = list(db.scalars(select(Customer)).all())
    demo_phones = settings.demo_candidate_phones_positional()
    for rank, best in enumerate(rank_candidates(offered, customers)):
        if has_any_attempt(best.customer, offered.id):
            continue
        # Reach the candidate on their own number; otherwise on the demo number
        # assigned to their rank (best -> DEMO_CANDIDATE_1_PHONE, 2nd -> _2_PHONE …).
        # The call always carries THIS candidate's name. If neither number exists
        # for this rank, the candidate is unreachable -> walk down to the next.
        demo = demo_phones[rank] if rank < len(demo_phones) else ""
        to_number = best.customer.phone_number or demo
        if not to_number:
            continue
        result = _place_outbound_call(
            customer=best.customer,
            current=best.current_appointment,
            offered=offered,
            to_number=to_number,
            dry_run=False,
            db=db,
        )
        result["candidate"] = {
            "customer_id": best.customer.id,
            "customer_name": best.customer.name,
            "score": best.score,
            "explanation": best.explanation,
        }
        return result
    return None


@calls_router.post("/outbound-call", response_model=dict, status_code=201)
def trigger_outbound_call(
    payload: OutboundCallRequest, db: Session = Depends(get_db)
) -> dict:
    current = db.get(Appointment, payload.appointment_id)
    if current is None:
        raise HTTPException(status_code=404, detail="Appointment not found")

    offered = db.get(Appointment, payload.offered_appointment_id)
    if offered is None:
        raise HTTPException(status_code=404, detail="Offered appointment not found")

    customer = db.get(Customer, current.customer_id)
    if customer is None:
        raise HTTPException(status_code=404, detail="Customer not found")

    to_number = payload.to_number or customer.phone_number
    if not to_number:
        raise HTTPException(
            status_code=422,
            detail="No phone number: pass to_number or set customer.phone_number",
        )

    return _place_outbound_call(
        customer=customer,
        current=current,
        offered=offered,
        to_number=to_number,
        dry_run=payload.dry_run,
        db=db,
    )


@calls_router.post("/recover/{appointment_id}", response_model=dict, status_code=201)
def recover_slot(
    appointment_id: int,
    dry_run: bool = False,
    customer_id: int | None = None,
    db: Session = Depends(get_db),
) -> dict:
    """Close the loop for a freed slot: rank candidates, call the best one.

    `appointment_id` is the slot that just freed up (the cancelled / offered
    slot). We rank waitlist candidates and place a call offering them this
    earlier slot in place of their current later appointment.

    Candidates already contacted about this slot (accepted / denied / no-answer)
    are skipped, so calling repeatedly walks down the ranking — this drives the
    demo's "next person gets called" flow. Pass `customer_id` to target a
    specific person from the ranked roster instead of taking the top one.
    """
    offered = db.get(Appointment, appointment_id)
    if offered is None:
        raise HTTPException(status_code=404, detail="Appointment not found")

    customers = list(db.scalars(select(Customer)).all())
    ranked = rank_candidates(offered, customers)
    if not ranked:
        raise HTTPException(
            status_code=404, detail="No eligible candidate found for this slot"
        )

    # Each rank maps to a demo number (best -> DEMO_CANDIDATE_1_PHONE, …). A
    # candidate is reachable on their own number or the one for their rank.
    demo_phones = settings.demo_candidate_phones_positional()

    def _reach(rank: int, r) -> str:  # noqa: ANN001
        demo = demo_phones[rank] if rank < len(demo_phones) else ""
        return r.customer.phone_number or demo

    if customer_id is not None:
        best, rank = next(
            ((r, i) for i, r in enumerate(ranked) if r.customer.id == customer_id),
            (None, -1),
        )
        if best is None:
            raise HTTPException(
                status_code=404,
                detail=f"Customer {customer_id} is not an eligible candidate",
            )
    else:
        # Walk down the ranking, skipping anyone already contacted for this slot
        # and any rank we can't reach (no own number and a blank demo slot).
        best, rank = next(
            (
                (r, i)
                for i, r in enumerate(ranked)
                if not has_any_attempt(r.customer, offered.id) and _reach(i, r)
            ),
            (None, -1),
        )
        if best is None:
            raise HTTPException(
                status_code=409,
                detail="No reachable candidate left to contact for this slot",
            )

    customer = best.customer
    current = best.current_appointment

    to_number = _reach(rank, best)
    if not to_number:
        raise HTTPException(
            status_code=422,
            detail=f"Candidate {customer.id} has no phone number on file",
        )

    result = _place_outbound_call(
        customer=customer,
        current=current,
        offered=offered,
        to_number=to_number,
        dry_run=dry_run,
        db=db,
    )
    result["candidate"] = {
        "customer_id": customer.id,
        "customer_name": customer.name,
        "score": best.score,
        "explanation": best.explanation,
    }
    return result


@calls_router.post(
    "/slot-taken/{customer_id}", response_model=dict, status_code=201
)
def notify_slot_taken(
    customer_id: int,
    dry_run: bool = False,
    db: Session = Depends(get_db),
) -> dict:
    """Call a patient back to say the earlier slot is gone ("schon vergeben").

    Used at the end of the demo: the first person couldn't be reached, the slot
    was meanwhile accepted by someone else, so we ring the first person back —
    with the callback agent — to let them know it's no longer available. We do
    NOT mark anything recovering; this is a courtesy call about their existing
    appointment, which stays as-is.
    """
    customer = db.get(Customer, customer_id)
    if customer is None:
        raise HTTPException(status_code=404, detail="Customer not found")

    to_number = customer.phone_number or settings.demo_fallback_number()
    if not to_number:
        raise HTTPException(
            status_code=422,
            detail=f"Customer {customer.id} has no phone number on file",
        )

    # The patient's own upcoming appointment is the call's anchor.
    upcoming = [a for a in customer.appointments if not a.cancelled]
    if not upcoming:
        raise HTTPException(
            status_code=404,
            detail=f"Customer {customer.id} has no appointment to reference",
        )
    current = min(upcoming, key=lambda a: a.start_time)

    result = _place_outbound_call(
        customer=customer,
        current=current,
        offered=current,
        to_number=to_number,
        dry_run=dry_run,
        db=db,
        slot_taken=True,
        mark_recovering=False,
    )
    result["customer"] = {"customer_id": customer.id, "customer_name": customer.name}
    return result
