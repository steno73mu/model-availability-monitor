"""Validated domain schemas shared across the monitor."""

from __future__ import annotations

from datetime import datetime, timezone

from pydantic import BaseModel, ConfigDict, Field

from .enums import (
    AccessStatus,
    CapabilityStatus,
    EvidenceStatus,
    ExecutionMode,
    Modality,
    ModelState,
    Protocol,
)

SCHEMA_VERSION = "1.2"


class DiscoveredModel(BaseModel):
    """A model discovered from a provider catalog, gateway, or manifest."""

    model_config = ConfigDict(use_enum_values=True)

    model_id: str = Field(min_length=1)
    source: str = "endpoint"
    category: str | None = None
    protocol: Protocol = Protocol.UNKNOWN
    modality: Modality = Modality.LLM_CHAT
    execution_mode: ExecutionMode = ExecutionMode.UNKNOWN
    source_uri: str | None = None
    metadata: dict[str, object] = Field(default_factory=dict)


class ProbeEvent(BaseModel):
    """One capability probe request/response outcome."""

    model_id: str = Field(min_length=1)
    tier: int = Field(ge=1, le=2)
    status_code: int | None = None
    state: ModelState | None = None
    latency_ms: float | None = Field(default=None, ge=0)
    ok: bool = False
    error: str | None = None
    retry_after_seconds: float | None = Field(default=None, ge=0)
    capability: str = "availability"
    idempotency_key: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ModelRecord(BaseModel):
    """A model row and its current evidence summary."""

    model_id: str
    provider: str = "nvidia-build"
    source_type: str | None = None
    source_uri: str | None = None
    source_id: str | None = None
    category: str | None = None
    protocol: str | None = None
    modality: str = Modality.LLM_CHAT.value
    execution_mode: str = ExecutionMode.UNKNOWN.value
    state: ModelState
    technical_score: float | None = Field(default=None, ge=0, le=1)
    p50_latency_ms: float | None = Field(default=None, ge=0)
    last_probe_at: datetime | None = None
    evidence_status: EvidenceStatus = EvidenceStatus.STALE_OR_EMPTY
    detail: str | None = None
    schema_version: str = SCHEMA_VERSION
    confidence: str = "UNKNOWN"
    access_status: AccessStatus = AccessStatus.UNKNOWN
    excluded_account_events: int = Field(default=0, ge=0)
    capabilities: dict[str, CapabilityStatus] = Field(default_factory=dict)


class Recommendation(BaseModel):
    """A ranked advisory candidate; never a runtime configuration change."""

    model_id: str
    state: ModelState
    technical_score: float | None = None
    rationale: str


class RecommendationReport(BaseModel):
    """Advisory report with an explicit no-configuration-modification contract."""

    evidence_status: EvidenceStatus
    recommendations: list[Recommendation] = Field(default_factory=list)
    advisory_only: bool = True
    config_modified: bool = False
    note: str | None = None
    generated_at: datetime
    schema_version: str = SCHEMA_VERSION
