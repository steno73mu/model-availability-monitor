"""Query and recommend must open the database read-only (mode=ro) and WAL."""

from __future__ import annotations

import sqlite3

import pytest

from model_monitor.domain.enums import ModelState
from model_monitor.domain.schemas import ProbeEvent
from model_monitor.storage.sqlite_store import SQLiteStore


def _available_probe(model_id="meta/llama-3.1-8b-instruct"):
    return ProbeEvent(
        model_id=model_id, tier=1, status_code=200, latency_ms=120.0, ok=True
    )


def test_read_only_connection_rejects_writes(store):
    store.upsert_model(
        "meta/llama-3.1-8b-instruct", "chat", "openai-chat-completions",
        ModelState.NOT_TESTED,
    )
    conn = store.connect(readonly=True)
    try:
        with pytest.raises(sqlite3.OperationalError):
            conn.execute(
                "INSERT INTO models (model_id, state, updated_at)"
                " VALUES ('x', 'AVAILABLE', 'now')"
            )
    finally:
        conn.close()


def test_journal_mode_is_wal(store):
    conn = store.connect()
    try:
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
    finally:
        conn.close()
    assert mode.lower() == "wal"


def test_query_returns_records_with_evidence_status(store):
    model_id = "meta/llama-3.1-8b-instruct"
    store.upsert_model(
        model_id, "chat", "openai-chat-completions", ModelState.NOT_TESTED
    )
    store.record_probe_events(
        [_available_probe(model_id)], {model_id: ModelState.AVAILABLE}, {model_id: 0.97}
    )
    records = store.query()
    assert len(records) == 1
    record = records[0]
    assert record.state is ModelState.AVAILABLE
    assert record.technical_score == 0.97
    from model_monitor.domain.enums import EvidenceStatus

    assert record.evidence_status == EvidenceStatus.FRESH


def test_query_on_missing_database_returns_empty(tmp_path):
    store = SQLiteStore(tmp_path / "missing.db")
    assert store.query() == []


def test_recent_probe_is_visible_for_dedup(store):
    model_id = "meta/llama-3.1-8b-instruct"
    store.record_probe_events(
        [_available_probe(model_id)], {model_id: ModelState.AVAILABLE}, {model_id: 0.97}
    )
    assert store.last_probe_at(model_id) is not None
    assert store.last_probe_at("unknown/model") is None