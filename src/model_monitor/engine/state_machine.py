"""State machine: map a probe event to a :class:`ModelState`."""

from __future__ import annotations

from ..domain.enums import ModelState
from ..domain.schemas import ProbeEvent

UNAVAILABLE_STATUS = (503, 502, 500, 504)


def classify(event: ProbeEvent) -> ModelState:
    """Resolve the state implied by a single probe outcome."""
    if event.status_code is None:
        # Transport error or a protocol we cannot test.
        if event.error and "unsupported" in event.error:
            return ModelState.UNSUPPORTED_TEST
        return ModelState.UNAVAILABLE

    if event.status_code == 200:
        latency = event.latency_ms or 0.0
        from ..connectors.nvidia import LATENCY_DEGRADED_MS

        if latency > LATENCY_DEGRADED_MS:
            return ModelState.DEGRADED
        return ModelState.AVAILABLE

    if event.status_code in (401, 403):
        return ModelState.AUTH_REQUIRED
    if event.status_code == 429:
        return ModelState.RATE_LIMITED
    if event.status_code in (404, 410):
        return ModelState.NOT_DEPLOYED
    if event.status_code == 400:
        return ModelState.UNSUPPORTED_TEST
    return ModelState.UNAVAILABLE