from datetime import datetime, timedelta, timezone

from model_monitor.domain.enums import ModelState
from model_monitor.domain.schemas import ProbeEvent
from model_monitor.storage.sqlite_store import SQLiteStore


def test_schema_migrations_are_idempotent_and_additive(tmp_path):
    store = SQLiteStore(tmp_path / "migrations.sqlite")
    store.init_schema()
    store.init_schema()
    context = store.probe_context("not-present")
    assert context == {}


def test_model_metadata_and_capability_evidence_round_trip(store):
    store.upsert_model(
        "nvidia/test-embed",
        "embeddings",
        "openai_embeddings_v1",
        ModelState.NOT_TESTED,
        modality="embeddings",
        execution_mode="hosted_serverless",
    )
    store.record_capability("nvidia/test-embed", "embeddings", "VERIFIED", "probe fixture")
    record = store.get_model("nvidia/test-embed")
    assert record is not None
    assert record.modality == "embeddings"
    assert record.execution_mode == "hosted_serverless"
    assert record.capabilities["embeddings"] == "VERIFIED"


def test_probe_history_and_failure_context_are_persisted(store):
    model_id = "nvidia/test-chat"
    store.upsert_model(model_id, "llm_chat", "openai_chat_v1", ModelState.NOT_TESTED)
    now = datetime.now(timezone.utc)
    events = [
        ProbeEvent(
            model_id=model_id, tier=1, status_code=503, ok=False,
            error="temporary failure", created_at=now,
        )
    ]
    store.record_probe_events(
        events,
        {model_id: ModelState.UNAVAILABLE},
        {model_id: None},
        failure_counts={model_id: 1},
        access_statuses={model_id: "UNKNOWN"},
    )
    context = store.probe_context(model_id)
    assert context["consecutive_failures"] == 1
    history = store.history(model_id)
    assert len(history) == 1
    assert history[0]["status_code"] == 503


def test_probe_event_idempotency_prevents_duplicate_evidence(store):
    model_id = "nvidia/idempotent"
    event = ProbeEvent(
        model_id=model_id, tier=1, status_code=200, latency_ms=10, ok=True,
        idempotency_key="stable-test-key",
    )
    for _ in range(2):
        store.record_probe_events([event], {model_id: ModelState.AVAILABLE}, {model_id: 1.0})
    history = store.history(model_id)
    assert len(history) == 1

def test_model_is_retired_after_three_missing_syncs_and_recovers(store):
    model_id = "nvidia/retiring-model"
    store.upsert_model(model_id, "llm_chat", "openai_chat_v1", ModelState.NOT_TESTED)
    assert store.reconcile_sync(set())["retired"] == 0
    assert store.reconcile_sync(set())["retired"] == 0
    assert store.reconcile_sync(set())["retired"] == 1
    assert store.get_model(model_id).state is ModelState.RETIRED
    assert store.reconcile_sync({model_id})["reappeared"] == 1
    assert store.get_model(model_id).state is ModelState.NOT_TESTED

def test_probe_error_secrets_are_redacted_before_database_persistence(store):
    model_id = "nvidia/secret-test"
    secret = "Bearer super-secret-token-value"
    event = ProbeEvent(
        model_id=model_id, tier=1, status_code=500, ok=False, error=secret
    )
    store.record_probe_events([event], {model_id: ModelState.UNAVAILABLE}, {model_id: None})
    conn = store.connect(readonly=True)
    try:
        stored = conn.execute(
            "SELECT error FROM probe_events WHERE model_id = ?", (model_id,)
        ).fetchone()[0]
    finally:
        conn.close()
    assert "super-secret-token-value" not in stored
    assert "[REDACTED]" in stored

def test_discovery_source_provenance_round_trips(store):
    source_uri = "https://build.nvidia.com/api/catalog"
    source_id = store.record_source("catalog", source_uri)
    store.upsert_model(
        "nvidia/catalog-model", "llm_chat", "openai_chat_v1", ModelState.NOT_TESTED,
        provider="nvidia-build", source_type="catalog",
        source_uri=source_uri, source_id=source_id,
    )
    record = store.get_model("nvidia/catalog-model")
    assert record.provider == "nvidia-build"
    assert record.source_type == "catalog"
    assert record.source_uri == source_uri
    assert record.source_id == source_id
