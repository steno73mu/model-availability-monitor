"""HTTP API contract tests; all provider traffic remains mocked/offline."""

from fastapi.testclient import TestClient
import pytest

from model_monitor.api import create_app
from model_monitor.domain.enums import ModelState
from model_monitor.domain.schemas import ProbeEvent
from model_monitor.storage.sqlite_store import SQLiteStore


def make_client(tmp_path):
    store = SQLiteStore(tmp_path / "api.db")
    store.init_schema()
    return TestClient(create_app(store=store))


def test_health_reports_service_and_schema(tmp_path):
    response = make_client(tmp_path).get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_models_returns_empty_registry(tmp_path):
    response = make_client(tmp_path).get("/models")
    assert response.status_code == 200
    assert response.json() == {"count": 0, "models": []}


def test_fresh_app_initializes_empty_registry(tmp_path):
    with TestClient(create_app(store=SQLiteStore(tmp_path / "fresh.db"))) as client:
        response = client.get("/models")
    assert response.status_code == 200
    assert response.json() == {"count": 0, "models": []}


def test_model_detail_accepts_provider_ids_with_slashes(tmp_path):
    client = make_client(tmp_path)
    store = client.app.state.store
    store.upsert_model(
        "nvidia/test-model", "llm_chat", "openai_chat_v1", ModelState.NOT_TESTED
    )

    response = client.get("/models/nvidia/test-model")
    assert response.status_code == 200
    assert response.json()["model_id"] == "nvidia/test-model"


def test_model_history_accepts_provider_ids_with_slashes(tmp_path):
    client = make_client(tmp_path)
    store = client.app.state.store
    store.upsert_model(
        "nvidia/test-model", "llm_chat", "openai_chat_v1", ModelState.NOT_TESTED
    )

    response = client.get("/models/nvidia/test-model/history")
    assert response.status_code == 200
    assert response.json() == {"model_id": "nvidia/test-model", "events": []}


def test_probe_requires_explicit_online_authorization(tmp_path):
    response = make_client(tmp_path).post(
        "/probe", json={"model_id": "meta/llama-3.1-8b-instruct"}
    )
    assert response.status_code == 403


def test_probe_rejects_unknown_model_without_network(tmp_path):
    response = make_client(tmp_path).post(
        "/probe",
        json={"model_id": "unknown/model", "online": True},
    )
    assert response.status_code == 404


@pytest.mark.parametrize(
    ("status_code", "error", "expected_state"),
    [
        (410, "model retired", ModelState.RETIRED),
        (404, "model endpoint not exposed", ModelState.UNAVAILABLE),
    ],
)
def test_probe_persists_distinct_provider_retirement_and_not_found_states(
    tmp_path, monkeypatch, status_code, error, expected_state
):
    import model_monitor.api as api_module

    store = SQLiteStore(tmp_path / f"probe-{status_code}.db")
    store.init_schema()
    model_id = "nvidia/test-model"
    store.upsert_model(
        model_id, "llm_chat", "openai_chat_v1", ModelState.NOT_TESTED
    )

    class FakeConnector:
        def probe(self, requested_id, *, category, online, tier=1, capability="availability"):
            assert requested_id == model_id
            assert online is True
            return ProbeEvent(
                model_id=requested_id,
                tier=tier,
                status_code=status_code,
                ok=False,
                error=error,
                capability=capability,
            )

    monkeypatch.setattr(api_module, "NVIDIAConnector", FakeConnector)
    response = TestClient(create_app(store=store)).post(
        "/probe",
        json={"model_id": model_id, "online": True, "force": True},
    )

    assert response.status_code == 200
    assert response.json()["probe_events"][0]["status_code"] == status_code
    assert response.json()["probe_events"][0]["state"] == expected_state.value
    assert store.get_model(model_id).state is expected_state
