"""HTTP API contract tests; all provider traffic remains mocked/offline."""

from fastapi.testclient import TestClient

from model_monitor.api import create_app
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
