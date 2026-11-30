"""Pydantic schemas shared across the monitor (schema version 1.2)."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from .enums import EvidenceStatus, ModelState

SCHEMA_VERSION = "1.2"


class DiscoveredModel(BaseModel):
    """A model found by Tier 0 discovery (endpoint listing or optional catalog)."""

    model_id: str
    source: str = "endpoint"  # "endpoint" | "catalog"
    category: str | None = None
    protocol: str | None = None
    modality: str = "llm_chat"
    execution_mode: str = "unknown"


class ProbeEvent(BaseModel):
    """One probe request/response outcome."""

    model_id: str
    tier: int  # 1 = minimal, 2 = fuller
    status_code: int | None = None
    latency_ms: float | None = None
    ok: bool = False
    error: str | None = None
    retry_after_seconds: float | None = None


class ModelRecord(BaseModel):
    """A model row as persisted in SQLite."""

    model_id: str
    category: str | None = None
    protocol: str | None = None
    state: ModelState
    technical_score: float | None = None
    last_probe_at: datetime | None = None
    evidence_status: EvidenceStatus = EvidenceStatus.STALE_OR_EMPTY
    detail: str | None = None
    schema_version: str = SCHEMA_VERSION
    confidence: str = "UNKNOWN"
    access_status: str = "UNKNOWN"


class Recommendation(BaseModel):
    """A ranked candidate produced by the recommender."""

    model_id: str
    state: ModelState
    technical_score: float | None = None
    rationale: str


class RecommendationReport(BaseModel):
    """Recommendation output. `config_modified` is always False by design."""

    evidence_status: EvidenceStatus
    recommendations: list[Recommendation] = Field(default_factory=list)
    config_modified: bool = False
    note: str | None = None
    generated_at: datetime
    schema_version: str = SCHEMA_VERSION