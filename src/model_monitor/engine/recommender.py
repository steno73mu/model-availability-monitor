"""Recommender: rank fresh candidates; never touch any configuration."""

from __future__ import annotations

from datetime import datetime, timezone

from ..domain.enums import EvidenceStatus, ModelState
from ..domain.schemas import ModelRecord, Recommendation, RecommendationReport

# Lower number = more desirable state.
_STATE_PRIORITY: dict[ModelState, int] = {
    ModelState.AVAILABLE: 0,
    ModelState.DEGRADED: 1,
    ModelState.RATE_LIMITED: 2,
    ModelState.AUTH_REQUIRED: 3,
    ModelState.UNSUPPORTED_TEST: 4,
    ModelState.UNAVAILABLE: 5,
    ModelState.NOT_DEPLOYED: 6,
    ModelState.RETIRED: 7,
    ModelState.NOT_LISTED: 8,
    ModelState.NOT_TESTED: 9,
}


def _rationale(record: ModelRecord) -> str:
    score = "n/a" if record.technical_score is None else f"{record.technical_score:.3f}"
    latency = "n/a" if record.p50_latency_ms is None else f"{record.p50_latency_ms:.1f}ms"
    return (
        f"state={record.state.value}, technical_score={score}, "
        f"p50_latency={latency}, modality={record.modality}, "
        f"protocol={record.protocol or 'unknown'}"
    )


class Recommender:
    """Read-only advisor.

    It never writes the database and never edits configuration files: the
    returned report always carries ``config_modified: False``.
    """

    def __init__(self, store, *, fresh_within_seconds: int = 86_400, limit: int = 10) -> None:
        self.store = store
        self.fresh_within_seconds = fresh_within_seconds
        self.limit = limit

    def recommend(
        self,
        *,
        states: list[ModelState] | None = None,
        task: str | None = None,
        require_capabilities: list[str] | None = None,
        max_latency_ms: float | None = None,
    ) -> RecommendationReport:
        records = self.store.query(
            limit=self.limit * 100, fresh_within_seconds=self.fresh_within_seconds
        )
        if states is not None:
            wanted = set(states)
            records = [r for r in records if r.state in wanted]
        if task:
            records = [r for r in records if r.modality == task or r.category == task]
        if require_capabilities:
            records = [
                r for r in records
                if all(r.capabilities.get(name) == "VERIFIED" for name in require_capabilities)
            ]
        if max_latency_ms is not None:
            records = [
                r for r in records
                if r.p50_latency_ms is not None and r.p50_latency_ms <= max_latency_ms
            ]

        fresh = [r for r in records if r.evidence_status == EvidenceStatus.FRESH]
        if not fresh:
            return RecommendationReport(
                evidence_status=EvidenceStatus.STALE_OR_EMPTY,
                recommendations=[],
                note="no fresh evidence; run 'model-monitor probe --online' to refresh",
                generated_at=datetime.now(timezone.utc),
            )

        ranked = sorted(
            fresh,
            key=lambda r: (
                _STATE_PRIORITY.get(r.state, 99),
                -(r.technical_score or 0.0),
                r.model_id,
            ),
        )
        recommendations = [
            Recommendation(
                model_id=r.model_id,
                state=r.state,
                technical_score=r.technical_score,
                rationale=_rationale(r),
            )
            for r in ranked[: self.limit]
        ]
        return RecommendationReport(
            evidence_status=EvidenceStatus.FRESH,
            recommendations=recommendations,
            note=f"{len(recommendations)} fresh candidate(s)",
            generated_at=datetime.now(timezone.utc),
        )