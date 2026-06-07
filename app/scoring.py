"""Candidate scoring & ranking for appointment recovery.

When a slot frees up we need to decide *who* to call first. We train a small
LogisticRegression on synthetically generated data whose label-generating
function encodes our domain assumptions (flexible, younger-ish, historically
cooperative patients who are offered a meaningfully earlier slot are more likely
to say yes). The model gives us a probability plus per-feature contributions for
explainability ("called first because flexible AND slot is much earlier").

If the model can't be trained or scoring fails for any reason we fall back to a
transparent weighted heuristic that yields the same kind of 0..1 score, so the
ranking endpoint never hard-fails.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timezone

import numpy as np

from app.models.appointment import Appointment
from app.models.customer import Customer
from app.models.enums import RecoveryResult

# Feature order is fixed and shared between training and inference.
FEATURE_NAMES = (
    "flexibility",
    "age_norm",
    "acceptance_rate",
    "fatigue",
    "slot_advance_norm",
)

# Human-readable labels for explanations surfaced in the UI / to the jury.
FEATURE_LABELS = {
    "flexibility": "Flexibilität",
    "age_norm": "Alter",
    "acceptance_rate": "frühere Zusagen",
    "fatigue": "Kontakt-Häufigkeit",
    "slot_advance_norm": "wie viel früher der Slot ist",
}

# Successful = patient engaged and decided; these don't warrant a callback agent.
_UNSUCCESSFUL_RESULTS = {
    RecoveryResult.not_answered,
    RecoveryResult.voicemail,
    RecoveryResult.hung_up,
}

# Cap used to normalise how much earlier the offered slot is, in days.
_MAX_ADVANCE_DAYS = 14.0
# Cap used to normalise patient age into 0..1.
_MAX_AGE = 90.0


@dataclass
class CandidateFeatures:
    flexibility: float
    age_norm: float
    acceptance_rate: float
    fatigue: float
    slot_advance_norm: float

    def vector(self) -> list[float]:
        return [getattr(self, name) for name in FEATURE_NAMES]


@dataclass
class ScoreResult:
    customer: Customer
    current_appointment: Appointment
    score: float
    contributions: dict[str, float]
    used_model: bool
    explanation: str = ""
    features: dict[str, float] = field(default_factory=dict)


# --------------------------------------------------------------------------- #
# Feature extraction
# --------------------------------------------------------------------------- #
def _as_aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _age_years(birthdate: date | None, ref: date) -> float:
    if birthdate is None:
        return 40.0  # neutral default
    years = ref.year - birthdate.year
    if (ref.month, ref.day) < (birthdate.month, birthdate.day):
        years -= 1
    return float(max(0, years))


def _call_history(customer: Customer) -> tuple[float, float]:
    """Return (acceptance_rate, fatigue) from the customer's past recovery calls.

    fatigue grows with the number of prior calls (more calls -> more annoyed),
    normalised so 5+ calls ~= fully fatigued.
    """
    calls = list(customer.recovery_calls)
    if not calls:
        return 0.5, 0.0  # unknown acceptance, no fatigue
    accepted = sum(1 for c in calls if c.result is RecoveryResult.accepted)
    acceptance_rate = accepted / len(calls)
    fatigue = min(1.0, len(calls) / 5.0)
    return acceptance_rate, fatigue


def extract_features(
    customer: Customer,
    current_appointment: Appointment,
    offered_appointment: Appointment,
) -> CandidateFeatures:
    today = date.today()
    age = _age_years(customer.birthdate, today)
    acceptance_rate, fatigue = _call_history(customer)

    advance_days = (
        _as_aware(current_appointment.start_time)
        - _as_aware(offered_appointment.start_time)
    ).total_seconds() / 86400.0
    slot_advance_norm = max(0.0, min(1.0, advance_days / _MAX_ADVANCE_DAYS))

    return CandidateFeatures(
        flexibility=float(customer.flexibility),
        age_norm=max(0.0, min(1.0, age / _MAX_AGE)),
        acceptance_rate=acceptance_rate,
        fatigue=fatigue,
        slot_advance_norm=slot_advance_norm,
    )


# --------------------------------------------------------------------------- #
# Model
# --------------------------------------------------------------------------- #
class _FlexibilityModel:
    """Wraps a LogisticRegression trained on synthetic data.

    Keeps the trained coefficients around so we can report per-feature
    contributions (coef * feature value) for a given candidate.
    """

    def __init__(self) -> None:
        self._model = None
        self._mean: np.ndarray | None = None

    def train(self, n_samples: int = 4000, seed: int = 42) -> None:
        from sklearn.linear_model import LogisticRegression

        rng = np.random.default_rng(seed)
        flexibility = rng.uniform(0, 1, n_samples)
        age_norm = rng.uniform(0, 1, n_samples)
        acceptance_rate = rng.uniform(0, 1, n_samples)
        fatigue = rng.uniform(0, 1, n_samples)
        slot_advance_norm = rng.uniform(0, 1, n_samples)

        X = np.column_stack(
            [flexibility, age_norm, acceptance_rate, fatigue, slot_advance_norm]
        )

        # Ground-truth logit encoding our domain assumptions, plus noise.
        logit = (
            2.5 * flexibility
            - 0.8 * age_norm
            + 1.8 * acceptance_rate
            - 1.5 * fatigue
            + 2.0 * slot_advance_norm
            - 2.0
            + rng.normal(0, 0.5, n_samples)
        )
        prob = 1.0 / (1.0 + np.exp(-logit))
        y = (rng.uniform(0, 1, n_samples) < prob).astype(int)

        model = LogisticRegression(max_iter=1000)
        model.fit(X, y)
        self._model = model
        self._mean = X.mean(axis=0)

    @property
    def ready(self) -> bool:
        return self._model is not None

    def score(self, features: CandidateFeatures) -> tuple[float, dict[str, float]]:
        assert self._model is not None
        x = np.array(features.vector(), dtype=float)
        prob = float(self._model.predict_proba(x.reshape(1, -1))[0, 1])
        coef = self._model.coef_[0]
        # Contribution relative to the dataset mean keeps the numbers centred so
        # "above/below average" reads cleanly in the explanation.
        baseline = self._mean if self._mean is not None else np.zeros_like(x)
        contributions = {
            name: float(coef[i] * (x[i] - baseline[i]))
            for i, name in enumerate(FEATURE_NAMES)
        }
        return prob, contributions


_MODEL = _FlexibilityModel()


def get_model() -> _FlexibilityModel:
    return _MODEL


def init_model() -> None:
    """Train the in-memory model once at startup; tolerate failure (heuristic)."""
    try:
        _MODEL.train()
    except Exception as exc:  # noqa: BLE001 - never let scoring break startup
        print(f"scoring: model training failed, using heuristic fallback ({exc})")


# --------------------------------------------------------------------------- #
# Heuristic fallback
# --------------------------------------------------------------------------- #
def heuristic_score(features: CandidateFeatures) -> tuple[float, dict[str, float]]:
    weights = {
        "flexibility": 0.4,
        "slot_advance_norm": 0.3,
        "acceptance_rate": 0.2,
        "fatigue": -0.1,
    }
    contributions = {
        "flexibility": weights["flexibility"] * features.flexibility,
        "slot_advance_norm": weights["slot_advance_norm"] * features.slot_advance_norm,
        "acceptance_rate": weights["acceptance_rate"] * features.acceptance_rate,
        "fatigue": weights["fatigue"] * features.fatigue,
    }
    score = max(0.0, min(1.0, sum(contributions.values()) + 0.1))
    return score, contributions


# --------------------------------------------------------------------------- #
# Public scoring + ranking
# --------------------------------------------------------------------------- #
def _build_explanation(
    customer: Customer, contributions: dict[str, float]
) -> str:
    ranked = sorted(contributions.items(), key=lambda kv: abs(kv[1]), reverse=True)
    top = [FEATURE_LABELS.get(name, name) for name, val in ranked[:2] if val > 0]
    if not top:
        return f"{customer.name}: niedrige Priorität"
    return f"{customer.name} zuerst — wegen {' und '.join(top)}"


def score_candidate(
    customer: Customer,
    current_appointment: Appointment,
    offered_appointment: Appointment,
) -> ScoreResult:
    features = extract_features(customer, current_appointment, offered_appointment)
    model = get_model()
    used_model = False
    try:
        if model.ready:
            score, contributions = model.score(features)
            used_model = True
        else:
            score, contributions = heuristic_score(features)
    except Exception:  # noqa: BLE001
        score, contributions = heuristic_score(features)
        used_model = False

    return ScoreResult(
        customer=customer,
        current_appointment=current_appointment,
        score=score,
        contributions=contributions,
        used_model=used_model,
        explanation=_build_explanation(customer, contributions),
        features={name: getattr(features, name) for name in FEATURE_NAMES},
    )


def _is_valid_candidate(
    customer: Customer,
    offered: Appointment,
) -> Appointment | None:
    """Return the customer's appointment that the offered slot could replace.

    A candidate is valid if they have a non-cancelled appointment that starts
    *later* than the offered slot (so moving earlier makes sense) and the offered
    slot is not before their earliest acceptable date.
    """
    offered_start = _as_aware(offered.start_time)
    best: Appointment | None = None
    for appt in customer.appointments:
        if appt.id == offered.id or appt.cancelled:
            continue
        if _as_aware(appt.start_time) <= offered_start:
            continue
        if appt.earliest_possible_date and offered.start_time.date() < appt.earliest_possible_date:
            continue
        # Prefer the soonest later appointment as the one we'd move up.
        if best is None or appt.start_time < best.start_time:
            best = appt
    return best


def rank_candidates(
    offered_appointment: Appointment,
    customers: list[Customer],
) -> list[ScoreResult]:
    results: list[ScoreResult] = []
    offered_customer_id = offered_appointment.customer_id
    for customer in customers:
        if customer.id == offered_customer_id:
            continue
        current = _is_valid_candidate(customer, offered_appointment)
        if current is None:
            continue
        results.append(score_candidate(customer, current, offered_appointment))
    results.sort(key=lambda r: r.score, reverse=True)
    return results


def has_unsuccessful_attempt(customer: Customer, appointment_id: int) -> bool:
    """True if a prior recovery call for this slot didn't reach a decision."""
    for call in customer.recovery_calls:
        if call.appointment_id == appointment_id and call.result in _UNSUCCESSFUL_RESULTS:
            return True
    return False


def has_any_attempt(customer: Customer, appointment_id: int) -> bool:
    """True if the candidate was already called about this appointment.

    Used by the recovery loop to move on to the next-best candidate instead of
    re-dialing someone who already answered (accepted / denied) or was tried
    (no-answer / voicemail / hung-up) for this episode.
    """
    return any(call.appointment_id == appointment_id for call in customer.recovery_calls)
