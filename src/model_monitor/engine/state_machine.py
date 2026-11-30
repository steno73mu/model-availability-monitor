"""Deterministic availability state transitions for probe outcomes."""

from __future__ import annotations

from ..domain.enums import ExecutionMode, ModelState
from ..domain.schemas import ProbeEvent

LATENCY_DEGRADED_MS = 15_000.0


def classify(
    event: ProbeEvent,
    *,
    previous: ModelState | None = None,
    consecutive_failures: int = 0,
    baseline_p95_ms: float | None = None,
    execution_mode: ExecutionMode | str = ExecutionMode.UNKNOWN,
) -> ModelState:
    """Classify a probe without conflating account limits with model failures."""
    # Connector-generated unsupported-protocol events have no HTTP status.
    # A real provider response must be classified by its status code first:
    # error text is provider-controlled and may itself contain "unsupported".
    if event.status_code is None and event.error and "unsupported" in event.error.lower():
        return ModelState.UNSUPPORTED_TEST

    if event.status_code is None:
        if previous in (ModelState.AVAILABLE, ModelState.DEGRADED) and consecutive_failures == 0:
            return ModelState.DEGRADED
        return ModelState.UNAVAILABLE

    status = event.status_code
    if 200 <= status < 300:
        if not event.ok:
            return ModelState.UNAVAILABLE
        latency = event.latency_ms or 0.0
        exceeds_absolute = latency > LATENCY_DEGRADED_MS
        exceeds_baseline = baseline_p95_ms is not None and baseline_p95_ms > 0 and latency > 3 * baseline_p95_ms
        return ModelState.DEGRADED if exceeds_absolute or exceeds_baseline else ModelState.AVAILABLE

    if status in (401, 403):
        return ModelState.AUTH_REQUIRED
    if status == 429:
        return ModelState.RATE_LIMITED
    if status == 410:
        return ModelState.RETIRED
    if status == 404:
        mode = execution_mode.value if isinstance(execution_mode, ExecutionMode) else execution_mode
        return ModelState.NOT_DEPLOYED if mode == ExecutionMode.NIM_CONTAINER_DOWNLOADABLE.value else ModelState.UNAVAILABLE
    if status == 400:
        return ModelState.UNSUPPORTED_TEST

    # Transient 5xx responses: tolerate one failure only for a previously
    # working model. A never-available model fails immediately.
    if previous in (ModelState.AVAILABLE, ModelState.DEGRADED) and consecutive_failures == 0:
        return ModelState.DEGRADED
    return ModelState.UNAVAILABLE
