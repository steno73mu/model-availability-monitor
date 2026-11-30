"""Canonical enums for model state and evidence freshness."""

from __future__ import annotations

from enum import Enum


class ModelState(str, Enum):
    """Availability state of a model, resolved by the probe state machine."""

    NOT_TESTED = "NOT_TESTED"            # listed, never probed
    NOT_LISTED = "NOT_LISTED"            # present only in the optional catalog
    NOT_DEPLOYED = "NOT_DEPLOYED"        # endpoint responds 404/410 for the model
    UNSUPPORTED_TEST = "UNSUPPORTED_TEST"  # we cannot construct a meaningful probe
    AVAILABLE = "AVAILABLE"              # 200 within the degraded-latency threshold
    DEGRADED = "DEGRADED"                # 200 but slower than the threshold
    RATE_LIMITED = "RATE_LIMITED"        # 429
    AUTH_REQUIRED = "AUTH_REQUIRED"      # 401/403
    UNAVAILABLE = "UNAVAILABLE"          # 5xx or transport error
    RETIRED = "RETIRED"                  # known-deprecated model


class EvidenceStatus(str, Enum):
    """Whether stored evidence is fresh enough to trust."""

    FRESH = "FRESH"
    STALE_OR_EMPTY = "STALE_OR_EMPTY"


# States for which a negative result is a capability fact, not evidence of nothing.
NEGATIVE_STATES = frozenset(
    {
        ModelState.NOT_DEPLOYED,
        ModelState.UNSUPPORTED_TEST,
        ModelState.UNAVAILABLE,
        ModelState.RETIRED,
    }
)