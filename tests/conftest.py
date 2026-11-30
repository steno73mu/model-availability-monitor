"""Shared fixtures: every test runs offline with httpx.MockTransport."""

from __future__ import annotations

import httpx
import pytest

from model_monitor.storage.sqlite_store import SQLiteStore

CATALOG_MODELS = [
    {"id": "meta/llama-3.1-8b-instruct"},
    {"id": "nvidia/nv-embedqa-e5-v5"},
]


def mock_handler(request: httpx.Request) -> httpx.Response:
    """Deterministic fake NVIDIA endpoint (never touches the network)."""
    path = request.url.path
    if path == "/v1/models":
        return httpx.Response(200, json={"data": CATALOG_MODELS})
    if path == "/v1/chat/completions":
        return httpx.Response(200, json={"choices": [{"message": {"content": "pong"}}]})
    if path == "/v1/embeddings":
        return httpx.Response(200, json={"data": [{"embedding": [0.1, 0.2, 0.3]}]})
    if path == "/v1/rerank":
        return httpx.Response(200, json={"rankings": [{"index": 0, "score": 0.9}]})
    return httpx.Response(404, json={"error": "unknown path"})


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "monitor.db"


@pytest.fixture
def store(db_path):
    store = SQLiteStore(db_path)
    store.init_schema()
    return store


@pytest.fixture
def transport():
    return httpx.MockTransport(mock_handler)