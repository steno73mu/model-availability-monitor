"""Reliability scoring.

``technical_score`` measures observed capability. Rate-limit (429) and
authorization (401/403) responses say nothing about model quality, so they are
**excluded** from the score: they drive the state machine, not the score.
"""

from __future__ import annotations

from ..domain.schemas import ProbeEvent

# Infra/auth signals that must not influence the technical score.
EXCLUDED_STATUS_CODES = frozenset({429, 401, 403})

LATENCY_BUDGET_MS = 10_000.0


def _event_score(event: ProbeEvent) -> float:
    if event.ok and event.status_code == 200 and event.latency_ms is not None:
        clamped = min(event.latency_ms, LATENCY_BUDGET_MS)
        return round(max(0.0, 1.0 - clamped / LATENCY_BUDGET_MS), 4)
    return 0.0  # genuine failure counts against the score


def technical_score(events: list[ProbeEvent]) -> float | None:
    """Mean quality over non-excluded events; ``None`` if nothing is scoreable."""
    counted = [e for e in events if e.status_code not in EXCLUDED_STATUS_CODES]
    if not counted:
        return None
    return round(sum(_event_score(e) for e in counted) / len(counted), 4)