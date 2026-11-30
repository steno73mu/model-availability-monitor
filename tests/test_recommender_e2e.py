"""End-to-end: discover -> probe -> recommend, fully offline via MockTransport."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from model_monitor.connectors.nvidia import NVIDIAConnector
from model_monitor.domain.enums import EvidenceStatus, ModelState
from model_monitor.domain.schemas import DiscoveredModel
from model_monitor.engine.prober import Prober
from model_monitor.engine.recommender import Recommender


def _seed(store, connector, online=True):
    """Persist discovery (endpoint + catalog) and return only endpoint drafts."""
    discovered = connector.discover(online=online, catalog=[{"id": "catalog/only-model"}])
    for model in discovered:
        state = (
            ModelState.NOT_TESTED
            if model.source == "endpoint"
            else ModelState.NOT_LISTED
        )
        store.upsert_model(model.model_id, model.category, model.protocol, state)
    # Only endpoint-discovered models are probe candidates; catalog-only models
    # stay NOT_LISTED and are never probed.
    return [
        DiscoveredModel(model_id=m.model_id, category=m.category)
        for m in discovered
        if m.source == "endpoint"
    ]


def test_sync_probe_recommend_end_to_end(store, transport):
    connector = NVIDIAConnector(api_key="nvapi-unit-test-key", transport=transport)
    drafts = _seed(store, connector)

    prober = Prober(connector, store, budget_seconds=30.0)
    events = prober.run(drafts, online=True)
    assert events, "expected probe events"
    assert all(event.ok for event in events)
    assert {e.model_id for e in events} == {
        "meta/llama-3.1-8b-instruct",
        "nvidia/nv-embedqa-e5-v5",
    }

    report = Recommender(store).recommend()
    assert report.evidence_status == EvidenceStatus.FRESH
    assert report.config_modified is False
    ranked = {r.model_id: r for r in report.recommendations}
    assert set(ranked) == {"meta/llama-3.1-8b-instruct", "nvidia/nv-embedqa-e5-v5"}
    assert ranked["meta/llama-3.1-8b-instruct"].state is ModelState.AVAILABLE
    assert ranked["nvidia/nv-embedqa-e5-v5"].state is ModelState.AVAILABLE
    # the catalog-only model stays NOT_LISTED and is never recommended
    catalog_only = store.get_model("catalog/only-model")
    assert catalog_only.state is ModelState.NOT_LISTED


def test_prober_deduplicates_recently_probed_models(store, transport):
    connector = NVIDIAConnector(transport=transport)
    drafts = _seed(store, connector)
    first = Prober(connector, store).run(drafts, online=True)
    second = Prober(connector, store).run(drafts, online=True)
    assert first and not second  # fresh evidence is not re-probed


def test_prober_respects_budget(store, transport):
    connector = NVIDIAConnector(transport=transport)
    drafts = _seed(store, connector)
    events = Prober(connector, store, budget_seconds=0.0).run(drafts, online=True)
    assert events == []


def test_recommend_marks_stale_evidence(store, transport):
    connector = NVIDIAConnector(transport=transport)
    drafts = _seed(store, connector)
    Prober(connector, store).run(drafts, online=True)

    # Force staleness: move the evidence beyond the freshness window.
    old = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
    conn = store.connect()
    try:
        with conn:
            conn.execute("UPDATE models SET last_probe_at = ?", (old,))
    finally:
        conn.close()

    report = Recommender(store).recommend()
    assert report.evidence_status == EvidenceStatus.STALE_OR_EMPTY
    assert report.recommendations == []
    assert report.config_modified is False


def test_recommend_on_empty_store_is_stale(store):
    report = Recommender(store).recommend()
    assert report.evidence_status == EvidenceStatus.STALE_OR_EMPTY
    assert report.recommendations == []
    assert report.config_modified is False