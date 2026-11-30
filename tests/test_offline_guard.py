"""Remote calls must be impossible without explicit --online authorization."""

from __future__ import annotations

import httpx
import pytest

from model_monitor.connectors.nvidia import NVIDIAConnector
from model_monitor.security.sanitizer import (
    OnlineAuthorizationError,
    require_online_authorization,
)


def test_guard_raises_without_online():
    with pytest.raises(OnlineAuthorizationError):
        require_online_authorization(False)


def test_guard_allows_online():
    require_online_authorization(True)


def test_discovery_requires_online_and_never_touches_the_network():
    def exploding_handler(request: httpx.Request):
        raise AssertionError("network must not be used without --online")

    connector = NVIDIAConnector(
        api_key="nvapi-unit-test-key",
        transport=httpx.MockTransport(exploding_handler),
    )
    with pytest.raises(OnlineAuthorizationError):
        connector.discover(online=False)


def test_probe_requires_online():
    connector = NVIDIAConnector(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={}))
    )
    with pytest.raises(OnlineAuthorizationError):
        connector.probe(
            "meta/llama-3.1-8b-instruct", category="chat", online=False, tier=1
        )


def test_discovery_works_when_authorized(transport):
    connector = NVIDIAConnector(api_key="nvapi-unit-test-key", transport=transport)
    discovered = connector.discover(online=True)
    assert {m.model_id for m in discovered} == {
        "meta/llama-3.1-8b-instruct",
        "nvidia/nv-embedqa-e5-v5",
    }
    assert all(m.category and m.protocol for m in discovered)


def test_catalog_only_models_are_not_listed_by_endpoint(transport):
    connector = NVIDIAConnector(transport=transport)
    discovered = connector.discover(
        online=True, catalog=[{"id": "nvidia/nemotron-3-ultra"}]
    )
    by_id = {m.model_id: m for m in discovered}
    assert by_id["nvidia/nemotron-3-ultra"].source == "catalog"
    assert by_id["meta/llama-3.1-8b-instruct"].source == "endpoint"