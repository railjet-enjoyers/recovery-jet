"""Unit tests for candidate scoring & ranking (no DB / HTTP)."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from app.models.appointment import Appointment
from app.models.customer import Customer
from app.models.enums import CallDirection, RecoveryResult
from app.models.recovery_call import RecoveryCall
from app.scoring import (
    CandidateFeatures,
    has_unsuccessful_attempt,
    heuristic_score,
    rank_candidates,
)

BASE = datetime(2026, 6, 8, 9, 0, tzinfo=timezone.utc)


def _customer(cid: int, flexibility: float, calls=None) -> Customer:
    c = Customer(
        name=f"Customer {cid}",
        flexibility=flexibility,
        birthdate=date(1985, 1, 1),
        client_id=1,
    )
    c.id = cid
    c.recovery_calls = calls or []
    c.appointments = []
    return c


def _appt(aid: int, customer_id: int, start: datetime, cancelled=False) -> Appointment:
    a = Appointment(
        start_time=start,
        end_time=start + timedelta(minutes=45),
        cancelled=cancelled,
        recovering=False,
        customer_id=customer_id,
    )
    a.id = aid
    return a


def test_heuristic_score_rewards_flexibility_and_advance():
    high = CandidateFeatures(
        flexibility=0.9, age_norm=0.4, acceptance_rate=0.8,
        fatigue=0.0, slot_advance_norm=0.9,
    )
    low = CandidateFeatures(
        flexibility=0.1, age_norm=0.4, acceptance_rate=0.1,
        fatigue=0.9, slot_advance_norm=0.1,
    )
    high_score, _ = heuristic_score(high)
    low_score, _ = heuristic_score(low)
    assert high_score > low_score
    assert 0.0 <= low_score <= 1.0
    assert 0.0 <= high_score <= 1.0


def test_rank_candidates_orders_by_score_and_filters():
    offered = _appt(100, customer_id=999, start=BASE)

    # Flexible patient with a much later current appointment -> strong candidate.
    flex = _customer(1, flexibility=0.95)
    flex_current = _appt(1, 1, BASE + timedelta(days=5))
    flex.appointments = [flex_current]

    # Rigid patient, slightly later appointment -> weaker candidate.
    rigid = _customer(2, flexibility=0.05)
    rigid_current = _appt(2, 2, BASE + timedelta(hours=2))
    rigid.appointments = [rigid_current]

    # Patient whose only appointment is *earlier* than the offer -> excluded.
    earlier = _customer(3, flexibility=0.9)
    earlier.appointments = [_appt(3, 3, BASE - timedelta(days=1))]

    # The slot's own owner -> excluded.
    owner = _customer(999, flexibility=0.9)
    owner.appointments = [_appt(100, 999, BASE)]

    ranked = rank_candidates(offered, [flex, rigid, earlier, owner])
    ids = [r.customer.id for r in ranked]

    assert ids == [1, 2]  # earlier & owner filtered out, flex ranked first
    assert ranked[0].score >= ranked[1].score
    assert ranked[0].explanation


def test_rank_respects_earliest_possible_date():
    offered = _appt(100, customer_id=999, start=BASE)
    cust = _customer(1, flexibility=0.9)
    current = _appt(1, 1, BASE + timedelta(days=5))
    # Patient cannot take a slot before this date, which is after the offer.
    current.earliest_possible_date = (BASE + timedelta(days=3)).date()
    cust.appointments = [current]

    ranked = rank_candidates(offered, [cust])
    assert ranked == []


def test_has_unsuccessful_attempt():
    call = RecoveryCall(
        result=RecoveryResult.not_answered,
        direction=CallDirection.outgoing,
        start_time=BASE,
        appointment_id=1,
        customer_id=1,
    )
    cust = _customer(1, flexibility=0.5, calls=[call])
    assert has_unsuccessful_attempt(cust, appointment_id=1) is True
    assert has_unsuccessful_attempt(cust, appointment_id=2) is False

    accepted = RecoveryCall(
        result=RecoveryResult.accepted,
        direction=CallDirection.outgoing,
        start_time=BASE,
        appointment_id=3,
        customer_id=1,
    )
    cust2 = _customer(1, flexibility=0.5, calls=[accepted])
    assert has_unsuccessful_attempt(cust2, appointment_id=3) is False
