"""Time-decayed technical reliability with account-event exclusions."""

from __future__ import annotations

from datetime import datetime, timezone
from math import exp, log

from ..domain.enums import ModelState
from ..domain.schemas import ProbeEvent

EXCLUDED_STATUS_CODES = frozenset({429, 401, 403})
WINDOW_DAYS = 14
HALF_LIFE_DAYS = 5
LATENCY_DEGRADED_MS = 15_000.0
MINIMUM_SAMPLE_SIZE = 3


def _score(event: ProbeEvent) -> float | None:
    """Map technical outcomes to reliability without penalizing account limits."""
    if event.status_code in EXCLUDED_STATUS_CODES:
        return None
    if event.state is ModelState.AVAILABLE:
        return 1.0
    if event.state is ModelState.DEGRADED:
        return 0.5
    if event.state in (ModelState.UNAVAILABLE, ModelState.RETIRED, ModelState.NOT_DEPLOYED):
        return 0.0
    if event.state in (ModelState.AUTH_REQUIRED, ModelState.RATE_LIMITED, ModelState.UNSUPPORTED_TEST):
        return None
    if event.status_code is not None and 200 <= event.status_code < 300 and event.ok:
        if event.latency_ms is not None and event.latency_ms > LATENCY_DEGRADED_MS:
            return 0.5
        return 1.0
    if event.status_code is None and event.error and "unsupported" in event.error.lower():
        return None
    return 0.0


def weighted_score(events, now: datetime | None = None):
    """Return (score, technical_sample_count, confidence).

    Samples outside the rolling 14-day window and account-level 401/403/429
    events are excluded. Scores decay exponentially with a five-day half-life.
    Fewer than three technical observations deliberately produce no score.
    """
    now = now or datetime.now(timezone.utc)
    numerator = denominator = 0.0
    count = 0
    observed_days: set[object] = set()

    for event in events:
        value = _score(event)
        if value is None:
            continue
        observed_at = getattr(event, "created_at", None) or now
        if observed_at.tzinfo is None:
            observed_at = observed_at.replace(tzinfo=timezone.utc)
        age_days = max(0.0, (now - observed_at).total_seconds() / 86_400)
        if age_days > WINDOW_DAYS:
            continue
        weight = exp(-log(2) * age_days / HALF_LIFE_DAYS)
        numerator += value * weight
        denominator += weight
        count += 1
        observed_days.add(observed_at.date())

    if count < MINIMUM_SAMPLE_SIZE or denominator == 0:
        return None, count, "INSUFFICIENT_DATA"

    raw = numerator / denominator
    if count < 10:
        confidence = "LOW"
        raw = (count * raw + (10 - count) * 0.5) / 10
    elif count < 25 or len(observed_days) < 3:
        confidence = "MEDIUM"
    else:
        confidence = "HIGH"
    return round(raw, 4), count, confidence


def technical_score(events):
    """Convenience accessor for the score; returns None below minimum N."""
    score, _, _ = weighted_score(events)
    return score
