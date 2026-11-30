from datetime import datetime, timedelta, timezone

from model_monitor.domain.enums import ModelState
from model_monitor.domain.schemas import DiscoveredModel, ProbeEvent
from model_monitor.engine.prober import Prober


class FakeConnector:
    def __init__(self, events):
        self.events = list(events)
        self.calls = 0

    def probe(self, model_id, *, category, online, tier=1, capability="availability"):
        self.calls += 1
        event = self.events.pop(0)
        return event


def test_failure_streak_degrades_then_marks_unavailable(store):
    model_id = "example/chat"
    store.upsert_model(model_id, "llm_chat", "openai_chat_v1", ModelState.AVAILABLE)
    now = datetime.now(timezone.utc)
    connector = FakeConnector([
        ProbeEvent(model_id=model_id, tier=1, status_code=503, ok=False, created_at=now),
        ProbeEvent(model_id=model_id, tier=1, status_code=503, ok=False, created_at=now + timedelta(seconds=1)),
    ])
    prober = Prober(connector, store)
    target = [DiscoveredModel(model_id=model_id, category="llm_chat")]
    first = prober.run(target, online=True, force=True)
    assert first and store.get_model(model_id).state is ModelState.DEGRADED
    assert store.probe_context(model_id)["consecutive_failures"] == 1
    second = prober.run(target, online=True, force=True)
    assert second and store.get_model(model_id).state is ModelState.UNAVAILABLE
    assert store.probe_context(model_id)["consecutive_failures"] == 2


def test_rate_limit_sets_retry_after_cooldown(store):
    model_id = "example/limited"
    store.upsert_model(model_id, "llm_chat", "openai_chat_v1", ModelState.NOT_TESTED)
    connector = FakeConnector([
        ProbeEvent(model_id=model_id, tier=1, status_code=429, ok=False, retry_after_seconds=120)
    ])
    prober = Prober(connector, store)
    target = [DiscoveredModel(model_id=model_id, category="llm_chat")]
    assert prober.run(target, online=True)
    context = store.probe_context(model_id)
    assert context["cooldown_until"] > datetime.now(timezone.utc)
    assert context["consecutive_failures"] == 0
    assert prober.run(target, online=True, force=True) == []
    assert connector.calls == 1


def test_auth_required_blocks_automatic_retry_for_24_hours(store):
    model_id = "example/private"
    store.upsert_model(model_id, "llm_chat", "openai_chat_v1", ModelState.NOT_TESTED)
    connector = FakeConnector([
        ProbeEvent(model_id=model_id, tier=1, status_code=401, ok=False)
    ])
    prober = Prober(connector, store)
    target = [DiscoveredModel(model_id=model_id, category="llm_chat")]
    assert prober.run(target, online=True)
    context = store.probe_context(model_id)
    assert context["auth_blocked_until"] > datetime.now(timezone.utc) + timedelta(hours=23)
    assert context["consecutive_failures"] == 0
    assert prober.run(target, online=True, force=True) == []
    assert connector.calls == 1

def test_invalid_2xx_payload_counts_as_technical_failure(store):
    model_id = "example/invalid-payload"
    store.upsert_model(model_id, "llm_chat", "openai_chat_v1", ModelState.NOT_TESTED)
    connector = FakeConnector([
        ProbeEvent(model_id=model_id, tier=1, status_code=200, ok=False, error="invalid payload")
    ])
    prober = Prober(connector, store)
    assert prober.run(
        [DiscoveredModel(model_id=model_id, category="llm_chat")], online=True
    )
    assert store.get_model(model_id).state is ModelState.UNAVAILABLE
    assert store.probe_context(model_id)["consecutive_failures"] == 1
