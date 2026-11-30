"""technical_score must exclude 429 (rate limit) and 401/403 (auth)."""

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


def test_infra_and_auth_errors_are_excluded():
    baseline = technical_score([_event(200, 100.0)])
    with_infra = technical_score(
        [_event(200, 100.0), _event(429, 5.0), _event(401, 5.0), _event(403, 5.0)]
    )
    assert baseline == with_infra


def test_only_excluded_events_yield_no_score():
    assert technical_score([_event(429), _event(401), _event(403)]) is None
    assert EXCLUDED_STATUS_CODES == frozenset({429, 401, 403})


def test_genuine_failures_lower_the_score():
    clean = technical_score([_event(200, 100.0), _event(200, 120.0)])
    degraded = technical_score([_event(200, 100.0), _event(503, 1000.0, ok=False)])
    assert degraded < clean


def test_latency_reduces_the_score():
    fast = technical_score([_event(200, 100.0)])
    slow = technical_score([_event(200, 9_000.0)])
    assert slow < fast