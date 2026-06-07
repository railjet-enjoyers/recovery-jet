"""API tests against an in-memory SQLite DB (see conftest)."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest

from app.config import settings
from app.models.appointment import Appointment
from app.models.client import Client
from app.models.customer import Customer
from app.models.enums import CallDirection, RecoveryResult
from app.models.recovery_call import RecoveryCall

BASE = datetime(2026, 6, 8, 9, 0, tzinfo=timezone.utc)


@pytest.fixture()
def seeded(db_session):
    """A client + a freed slot + one strong waitlist candidate."""
    client = Client(name="Demo", minutes_saved=0)
    db_session.add(client)
    db_session.flush()

    # Owner of the freed (offered) slot.
    owner = Customer(name="Owner", flexibility=0.5, client_id=client.id,
                     phone_number="+4366000000001")
    # Candidate with a later appointment -> should be offered the earlier slot.
    cand = Customer(name="Candidate", flexibility=0.95, birthdate=date(1990, 1, 1),
                    client_id=client.id, phone_number="+4366000000002")
    db_session.add_all([owner, cand])
    db_session.flush()

    offered = Appointment(start_time=BASE, end_time=BASE + timedelta(minutes=45),
                          customer_id=owner.id)
    later = Appointment(start_time=BASE + timedelta(days=4),
                        end_time=BASE + timedelta(days=4, minutes=45),
                        customer_id=cand.id)
    db_session.add_all([offered, later])
    db_session.commit()

    return {"client": client, "owner": owner, "cand": cand,
            "offered": offered, "later": later}


def test_patch_cancels_appointment(client, seeded, monkeypatch):
    # Cancelling now auto-starts recovery; stub the dialing so no call goes out.
    from app.routers import fonio

    monkeypatch.setattr(fonio, "_place_outbound_call", lambda **kw: {"status": "ok"})
    aid = seeded["offered"].id
    resp = client.patch(f"/api/appointments/{aid}", json={"cancelled": True})
    assert resp.status_code == 200
    assert resp.json()["cancelled"] is True


def test_cancel_auto_starts_recovery(client, seeded, monkeypatch):
    # As soon as a slot is cancelled, the top candidate for it should be called.
    from app.routers import fonio

    placed: list[dict] = []
    monkeypatch.setattr(
        fonio, "_place_outbound_call", lambda **kw: placed.append(kw) or {"status": "ok"}
    )
    aid = seeded["offered"].id
    resp = client.patch(f"/api/appointments/{aid}", json={"cancelled": True})
    assert resp.status_code == 200
    assert len(placed) == 1
    assert placed[0]["customer"].id == seeded["cand"].id
    assert placed[0]["offered"].id == aid


def test_cancel_no_recovery_when_disabled(client, seeded, monkeypatch):
    from app.routers import fonio

    monkeypatch.setattr(settings, "fonio_auto_retry", False)
    placed: list[dict] = []
    monkeypatch.setattr(fonio, "_place_outbound_call", lambda **kw: placed.append(kw))
    aid = seeded["offered"].id
    resp = client.patch(f"/api/appointments/{aid}", json={"cancelled": True})
    assert resp.status_code == 200
    assert placed == []


def test_candidates_endpoint_ranks(client, seeded):
    aid = seeded["offered"].id
    resp = client.get(f"/api/appointments/{aid}/candidates")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) >= 1
    assert data[0]["customer_id"] == seeded["cand"].id
    assert "explanation" in data[0]
    # Scores are sorted descending.
    scores = [c["score"] for c in data]
    assert scores == sorted(scores, reverse=True)


def test_recover_dry_run_uses_reschedule_agent(client, seeded):
    aid = seeded["offered"].id
    resp = client.post(f"/api/fonio/recover/{aid}?dry_run=true")
    assert resp.status_code == 201
    body = resp.json()
    assert body["status"] == "dry_run"
    assert body["request"]["agentId"] == settings.fonio_agent_id
    assert body["candidate"]["customer_id"] == seeded["cand"].id


def test_recover_uses_callback_agent_after_failed_attempt(
    client, seeded, db_session, monkeypatch
):
    monkeypatch.setattr(settings, "fonio_callback_agent_id", "callback-agent-xyz")

    # A prior unsuccessful attempt is recorded on the freed slot (the episode),
    # which is where every attempt for this recovery is anchored.
    aid = seeded["offered"].id
    prior = RecoveryCall(
        result=RecoveryResult.not_answered,
        direction=CallDirection.outgoing,
        start_time=BASE,
        appointment_id=aid,
        customer_id=seeded["cand"].id,
    )
    db_session.add(prior)
    db_session.commit()

    # recover skips already-contacted candidates, so target this one explicitly;
    # the prior no-answer on the slot should route the call to the callback agent.
    resp = client.post(
        f"/api/fonio/recover/{aid}?dry_run=true&customer_id={seeded['cand'].id}"
    )
    assert resp.status_code == 201
    assert resp.json()["request"]["agentId"] == "callback-agent-xyz"


def test_webhook_stores_summary_and_resolves_slot(client, seeded, db_session):
    # Recovery calls anchor on the freed (offered) slot — that's the episode the
    # call is about and what pulses / turns green in the UI. The freed slot is
    # marked recovering while the call runs.
    offered = seeded["offered"]
    later = seeded["later"]
    offered.recovering = True
    db_session.commit()

    payload = {
        "phone_number": seeded["cand"].phone_number,
        "accepted": True,
        "summary": "Patient nimmt den früheren Termin gerne an.",
        "transcript": "... full transcript ...",
        # Context echoes the freed slot (episode) + the candidate's own slot.
        "context": {
            "offered_appointment_id": offered.id,
            "appointment_id": later.id,
            "customer_id": seeded["cand"].id,
        },
    }
    resp = client.post("/api/webhooks/fonio/call-result", json=payload)
    assert resp.status_code == 201
    assert resp.json()["result"] == "accepted"
    assert resp.json()["appointment_id"] == offered.id  # anchored on the episode

    call = db_session.query(RecoveryCall).one()
    assert call.summary == "Patient nimmt den früheren Termin gerne an."
    assert call.transcript == "... full transcript ..."
    assert call.appointment_id == offered.id

    db_session.refresh(offered)
    db_session.refresh(later)
    # Episode is no longer actively recovering; the freed slot is reassigned to the
    # candidate (a regular booking in their name), and the candidate's own later
    # appointment becomes a new opening.
    assert offered.recovering is False
    assert offered.cancelled is False
    assert offered.customer_id == seeded["cand"].id
    assert later.cancelled is True


def test_webhook_updates_pending_call_by_echoed_id(client, seeded, db_session):
    # The async result for a call we placed: we pre-created a pending row and
    # echoed its id in the context. The webhook must update THAT row in place
    # (not insert a new one) and read the outcome from the real payload shape
    # (extractionData.result, formatted transcript, startTimestamp/endTimestamp).
    offered = seeded["offered"]
    offered.recovering = True
    pending = RecoveryCall(
        result=RecoveryResult.not_answered,  # placeholder set when the call started
        direction=CallDirection.outgoing,
        start_time=BASE,
        appointment_id=offered.id,
        customer_id=seeded["cand"].id,
    )
    db_session.add(pending)
    db_session.commit()
    pending_id = pending.id

    payload = {
        "id": "847e8129-b688-4cfc-9cc4-7c48a2daf898",
        "summary": "Patient hat abgelehnt.",
        "transcript": [{"role": "agent", "content": "..."}],  # raw turns (ignored)
        "formattedTranscript": "agent: ...\nuser: ...",
        "startTimestamp": "2026-06-07T06:30:26.919Z",
        "endTimestamp": "2026-06-07T06:32:38.674Z",
        "extractionData": {"result": "denied", "AgentLearnings": "..."},
        "context": {"recovery_call_id": pending_id},
    }
    resp = client.post("/api/webhooks/fonio/call-result", json=payload)
    assert resp.status_code == 201
    assert resp.json()["recovery_call_id"] == pending_id
    assert resp.json()["result"] == "denied"

    # Same row updated, no second row inserted.
    call = db_session.query(RecoveryCall).one()
    assert call.id == pending_id
    assert call.result == RecoveryResult.denied
    assert call.transcript == "agent: ...\nuser: ..."
    assert call.summary == "Patient hat abgelehnt."
    assert call.end_time is not None

    db_session.refresh(offered)
    assert offered.recovering is False  # attempt finished


def test_webhook_auto_retries_next_candidate_on_denied(
    client, two_candidates, db_session, monkeypatch
):
    # A non-accepted result on a still-free slot must auto-call the next-best,
    # not-yet-contacted candidate. We stub the actual dialing so no network call
    # is made and assert who would be rung next.
    from app.routers import fonio

    offered = two_candidates["offered"]
    first = two_candidates["first"]
    second = two_candidates["second"]
    offered.recovering = True
    # The call we placed to the top candidate, echoed back as denied.
    pending = RecoveryCall(
        result=RecoveryResult.not_answered,
        direction=CallDirection.outgoing,
        start_time=BASE,
        appointment_id=offered.id,
        customer_id=first.id,
    )
    db_session.add(pending)
    db_session.commit()
    pending_id = pending.id

    placed: list[dict] = []

    def fake_place(**kwargs):
        placed.append(kwargs)
        return {"status": "ok"}

    monkeypatch.setattr(fonio, "_place_outbound_call", fake_place)

    payload = {
        "extractionData": {"result": "denied"},
        "context": {"recovery_call_id": pending_id},
    }
    resp = client.post("/api/webhooks/fonio/call-result", json=payload)
    assert resp.status_code == 201
    assert resp.json()["result"] == "denied"
    # Auto-retry chose the second candidate (first is already contacted).
    assert resp.json()["next_call"]["status"] == "placed"
    assert resp.json()["next_call"]["candidate"]["customer_id"] == second.id
    assert len(placed) == 1
    assert placed[0]["customer"].id == second.id
    assert placed[0]["offered"].id == offered.id


def test_webhook_no_retry_when_disabled(client, two_candidates, db_session, monkeypatch):
    from app.routers import fonio

    monkeypatch.setattr(settings, "fonio_auto_retry", False)
    offered = two_candidates["offered"]
    first = two_candidates["first"]
    pending = RecoveryCall(
        result=RecoveryResult.not_answered,
        direction=CallDirection.outgoing,
        start_time=BASE,
        appointment_id=offered.id,
        customer_id=first.id,
    )
    db_session.add(pending)
    db_session.commit()

    placed: list[dict] = []
    monkeypatch.setattr(fonio, "_place_outbound_call", lambda **kw: placed.append(kw))

    resp = client.post(
        "/api/webhooks/fonio/call-result",
        json={"extractionData": {"result": "denied"}, "context": {"recovery_call_id": pending.id}},
    )
    assert resp.status_code == 201
    assert "next_call" not in resp.json()  # retry skipped entirely
    assert placed == []


@pytest.fixture()
def two_candidates(db_session):
    """A freed slot with two eligible candidates (for the walk-down flow)."""
    client = Client(name="Demo", minutes_saved=0)
    db_session.add(client)
    db_session.flush()

    owner = Customer(name="Owner", flexibility=0.5, client_id=client.id,
                     phone_number="+4366000000001")
    first = Customer(name="First", flexibility=0.95, birthdate=date(1990, 1, 1),
                     client_id=client.id, phone_number="+4366000000002")
    second = Customer(name="Second", flexibility=0.9, birthdate=date(1990, 1, 1),
                      client_id=client.id, phone_number="+4366000000003")
    db_session.add_all([owner, first, second])
    db_session.flush()

    offered = Appointment(start_time=BASE, end_time=BASE + timedelta(minutes=45),
                          customer_id=owner.id, cancelled=True)
    # Bigger advance (current appointment further out) scores higher, so give
    # First the later appointment plus higher flexibility -> ranks ahead.
    first_appt = Appointment(start_time=BASE + timedelta(days=6),
                             end_time=BASE + timedelta(days=6, minutes=45),
                             customer_id=first.id)
    second_appt = Appointment(start_time=BASE + timedelta(days=3),
                              end_time=BASE + timedelta(days=3, minutes=45),
                              customer_id=second.id)
    db_session.add_all([offered, first_appt, second_appt])
    db_session.commit()

    return {"offered": offered, "first": first, "second": second,
            "first_appt": first_appt, "second_appt": second_appt}


def test_recover_skips_already_contacted(client, two_candidates, db_session):
    offered = two_candidates["offered"]
    first = two_candidates["first"]

    # First attempt -> top candidate (First).
    r1 = client.post(f"/api/fonio/recover/{offered.id}?dry_run=true")
    assert r1.status_code == 201
    assert r1.json()["candidate"]["customer_id"] == first.id

    # Record that First was reached (anchored on the freed slot) but said no.
    db_session.add(RecoveryCall(
        result=RecoveryResult.denied,
        direction=CallDirection.outgoing,
        start_time=BASE,
        appointment_id=offered.id,
        customer_id=first.id,
    ))
    db_session.commit()
    # Mirror a fresh request session so the new call shows up on the
    # already-loaded recovery_calls relationship (expire_on_commit=False keeps
    # the previously-loaded collection cached otherwise).
    db_session.expire_all()

    # Next attempt skips First and walks to Second.
    r2 = client.post(f"/api/fonio/recover/{offered.id}?dry_run=true")
    assert r2.status_code == 201
    assert r2.json()["candidate"]["customer_id"] == two_candidates["second"].id


def test_recover_target_specific_candidate(client, two_candidates):
    offered = two_candidates["offered"]
    second = two_candidates["second"]
    resp = client.post(
        f"/api/fonio/recover/{offered.id}?dry_run=true&customer_id={second.id}"
    )
    assert resp.status_code == 201
    assert resp.json()["candidate"]["customer_id"] == second.id


def test_recover_assigns_demo_phone_by_rank(client, two_candidates, db_session, monkeypatch):
    # Phoneless candidates fall back to the demo number for THEIR rank. With slot 1
    # blank and slot 2 set, the best candidate is unreachable and the call goes to
    # the second-best, dialled on demo phone 2 (carrying that candidate's name).
    monkeypatch.setattr(settings, "demo_candidate_1_phone", "")
    monkeypatch.setattr(settings, "demo_candidate_2_phone", "+49DEMO2")
    monkeypatch.setattr(settings, "demo_candidate_3_phone", "")
    monkeypatch.setattr(settings, "demo_candidate_4_phone", "")
    two_candidates["first"].phone_number = None
    two_candidates["second"].phone_number = None
    db_session.commit()

    offered = two_candidates["offered"]
    resp = client.post(f"/api/fonio/recover/{offered.id}?dry_run=true")
    assert resp.status_code == 201
    body = resp.json()
    assert body["request"]["toNumber"] == "+49DEMO2"
    assert body["candidate"]["customer_id"] == two_candidates["second"].id


def test_slot_taken_uses_taken_agent(client, two_candidates, monkeypatch):
    # Three distinct agents configured: slot-taken must pick the dedicated taken
    # agent, not the retry/callback one.
    monkeypatch.setattr(settings, "fonio_callback_agent_id", "callback-agent-xyz")
    monkeypatch.setattr(settings, "fonio_taken_agent_id", "taken-agent-789")
    first = two_candidates["first"]
    resp = client.post(f"/api/fonio/slot-taken/{first.id}?dry_run=true")
    assert resp.status_code == 201
    body = resp.json()
    assert body["status"] == "dry_run"
    assert body["agent_role"] == "taken"
    assert body["request"]["agentId"] == "taken-agent-789"
    assert body["request"]["context"]["slotTaken"] is True


def test_slot_taken_falls_back_to_callback_then_reschedule(
    client, two_candidates, monkeypatch
):
    # No dedicated taken agent -> fall back to callback; none of either -> reschedule.
    monkeypatch.setattr(settings, "fonio_taken_agent_id", "")
    monkeypatch.setattr(settings, "fonio_callback_agent_id", "callback-agent-xyz")
    first = two_candidates["first"]
    resp = client.post(f"/api/fonio/slot-taken/{first.id}?dry_run=true")
    assert resp.json()["request"]["agentId"] == "callback-agent-xyz"


def test_recover_role_is_reschedule_on_first_call(client, seeded):
    aid = seeded["offered"].id
    resp = client.post(f"/api/fonio/recover/{aid}?dry_run=true")
    assert resp.json()["agent_role"] == "reschedule"


def test_insights_aggregates(client, seeded, db_session):
    # One accepted call on the freed slot -> it counts as recovered, and its
    # duration feeds minutes_saved.
    offered = seeded["offered"]
    db_session.add(RecoveryCall(
        result=RecoveryResult.accepted,
        direction=CallDirection.outgoing,
        start_time=BASE,
        appointment_id=offered.id,
        customer_id=seeded["cand"].id,
    ))
    db_session.add(RecoveryCall(
        result=RecoveryResult.denied,
        direction=CallDirection.outgoing,
        start_time=BASE,
        appointment_id=offered.id,
        customer_id=seeded["cand"].id,
    ))
    db_session.commit()

    resp = client.get("/api/insights")
    assert resp.status_code == 200
    body = resp.json()
    assert body["appointments_total"] == 2
    assert body["calls_total"] == 2
    assert body["slots_recovered"] == 1
    assert body["minutes_saved"] == 45  # the offered slot is 45 min
    assert body["calls_by_result"]["accepted"] == 1
    assert body["calls_by_result"]["denied"] == 1
    assert body["acceptance_rate"] == 0.5
