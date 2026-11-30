"""Technical reliability excludes account events and requires a minimum sample."""

from __future__ import annotations

from model_monitor.domain.schemas import ProbeEvent
from model_monitor.engine.reliability import EXCLUDED_STATUS_CODES, technical_score


def _event(status_code, latency_ms=100.0, ok=True, tier=1, model_id="m"):
    return ProbeEvent(
        model_id=model_id,
        tier=tier,
        status_code=status_code,
        latency_ms=latency_ms,
        ok=ok,
    )


def _repeat(event, count=3):
    return [event.model_copy() for _ in range(count)]


def test_infra_and_auth_errors_are_excluded():
    successes = [_event(200) for _ in range(3)]
    baseline = technical_score(successes)
    with_infra = technical_score(
        successes + [_event(429, 5.0), _event(401, 5.0), _event(403, 5.0)]
    )
    assert baseline == with_infra == 0.65


def test_only_excluded_events_yield_no_score():
    assert technical_score([_event(429), _event(401), _event(403)]) is None
    assert EXCLUDED_STATUS_CODES == frozenset({429, 401, 403})


def test_fewer_than_three_technical_events_yield_no_score():
    assert technical_score([_event(200), _event(200)]) is None


def test_genuine_failures_lower_the_score():
    clean = technical_score([_event(200) for _ in range(3)])
    degraded = technical_score(
        [_event(200), _event(200), _event(503, 1000.0, ok=False)]
    )
    assert clean == 0.65
    assert degraded is not None and degraded < clean


def test_latency_degradation_reduces_the_score():
    fast = technical_score([_event(200, 100.0) for _ in range(3)])
    slow = technical_score([_event(200, 20_000.0) for _ in range(3)])
    assert fast == 0.65
    assert slow == 0.5

def test_classified_degraded_state_contributes_half_credit():
    from model_monitor.domain.enums import ModelState
    events = [
        _event(200),
        _event(200),
        _event(200),
    ]
    events[0].state = ModelState.DEGRADED
    events[1].state = ModelState.AVAILABLE
    events[2].state = ModelState.AVAILABLE
    score = technical_score(events)
    assert score == 0.6
