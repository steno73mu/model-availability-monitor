"""NVIDIA connector: Tier 0 discovery, category/protocol classification, probes.

Every public method calls :func:`require_online_authorization` *before* building
a client, so nothing touches the network unless the operator passed ``--online``.
For tests the constructor accepts an ``httpx`` transport (e.g.
``httpx.MockTransport``), which keeps the suite 100% offline.
"""

from __future__ import annotations

import os
import time
from collections.abc import Iterable
from typing import Any

import httpx

from ..domain.schemas import DiscoveredModel, ProbeEvent
from ..security.sanitizer import (
    redact_secrets,
    require_online_authorization,
)

DEFAULT_BASE_URL = "https://integrate.api.nvidia.com"
NVIDIA_CATALOG_URL = os.environ.get("NVIDIA_CATALOG_URL", "https://integrate.api.nvidia.com/v1/models")

LATENCY_DEGRADED_MS = 15_000.0

# ----------------------------------------------------------------------
# Classification (id -> category -> protocol)
# ----------------------------------------------------------------------

_CATEGORY_RULES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("embed",), "embeddings"),
    (("rerank",), "reranking"),
    (("flux", "sdxl", "diffusion", "image"), "image-generation"),
    (("asr", "whisper", "parakeet", "transcribe"), "speech-recognition"),
    (("tts", "magpie", "speech"), "speech-synthesis"),
    (("vision", "vila", "paligemma", "vlm"), "vision"),
    (("guard", "safety"), "safety"),
    (("bevformer", "streampetr", "detection", "perception"), "perception"),
)

_PROTOCOL_BY_CATEGORY: dict[str, str] = {
    "embeddings": "openai-embeddings",
    "reranking": "rerank-api",
    "image-generation": "image-generation-api",
    "speech-recognition": "asr-api",
    "speech-synthesis": "tts-api",
    "vision": "openai-chat-completions",
    "safety": "openai-chat-completions",
    "perception": "perception-api",
}

# Protocols for which we cannot build a meaningful text probe.
UNSUPPORTED_PROTOCOLS = frozenset({"asr-api", "tts-api", "perception-api"})


def classify_category(model_id: str) -> str:
    lowered = model_id.lower()
    for keywords, category in _CATEGORY_RULES:
        if any(keyword in lowered for keyword in keywords):
            return category
    return "llm_chat"


def classify_protocol(category: str | None) -> str:
    if not category:
        return "openai-chat-completions"
    return _PROTOCOL_BY_CATEGORY.get(category, "openai-chat-completions")


class NVIDIAConnector:
    """Talks to the NVIDIA model endpoint (injectable transport for tests)."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        base_url: str = DEFAULT_BASE_URL,
        transport: httpx.BaseTransport | None = None,
        timeout: float = 15.0,
    ) -> None:
        self.api_key = api_key if api_key is not None else os.environ.get("NVIDIA_API_KEY")
        self.base_url = base_url.rstrip("/")
        self._transport = transport
        self._timeout = timeout

    # ------------------------------------------------------------------ client
    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def _client(self) -> httpx.Client:
        return httpx.Client(
            transport=self._transport, base_url=self.base_url,
            timeout=self._timeout, headers=self._headers(),
        )

    # -------------------------------------------------------------- discovery
    def discover(
        self, *, online: bool, catalog: Iterable[dict[str, Any]] | None = None
    ) -> list[DiscoveredModel]:
        """Tier 0 discovery: GET /v1/models (plus optional static catalog)."""
        require_online_authorization(online)
        discovered: dict[str, DiscoveredModel] = {}
        with self._client() as client:
            response = client.get(os.environ.get("NVIDIA_CATALOG_URL", "/v1/models"))
            response.raise_for_status()
            payload = response.json()
        for item in payload.get("data", []):
            if isinstance(item, dict) and item.get("id"):
                model_id = str(item["id"])
                discovered[model_id] = DiscoveredModel(
                    model_id=model_id, source="endpoint"
                )
        for entry in catalog or []:
            model_id = str(entry.get("id"))
            if model_id and model_id not in discovered:
                discovered[model_id] = DiscoveredModel(
                    model_id=model_id, source="catalog"
                )
        for model in discovered.values():
            model.category = classify_category(model.model_id)
            model.protocol = classify_protocol(model.category)
        return list(discovered.values())

    # ------------------------------------------------------------------ probes
    def _probe_request(
        self, protocol: str, model_id: str, tier: int
    ) -> tuple[str, dict[str, Any]] | None:
        bigger = 64 if tier >= 2 else 1
        if protocol in ("openai-chat-completions",):
            return (
                "/v1/chat/completions",
                {
                    "model": model_id,
                    "messages": [{"role": "user", "content": "ping"}],
                    "max_tokens": bigger,
                    "temperature": 0,
                },
            )
        if protocol in ("embeddings-api", "openai-embeddings"):
            return ("/v1/embeddings", {"model": model_id, "input": "ping" * (1 if tier == 1 else 4)})
        if protocol == "image-generation-api":
            return ("/v1/images/generations", {"model": model_id, "prompt": "ping", "n": 1})
        if protocol == "rerank-api":
            return ("/v1/rerank", {"model": model_id, "query": "ping", "documents": ["ping"]})
        return None  # UNSUPPORTED_TEST

    def probe(
        self, model_id: str, *, category: str | None, online: bool, tier: int = 1
    ) -> ProbeEvent:
        """Probe a single model (Tier 1 minimal, Tier 2 fuller)."""
        require_online_authorization(online)
        protocol = classify_protocol(category)
        request = self._probe_request(protocol, model_id, tier)
        if request is None:
            return ProbeEvent(
                model_id=model_id, tier=tier, status_code=None, latency_ms=None,
                ok=False, error="unsupported test protocol",
            )
        url, payload = request
        start = time.monotonic()
        try:
            with self._client() as client:
                response = client.post(url, json=payload)
            latency_ms = round((time.monotonic() - start) * 1000, 2)
            ok = 200 <= response.status_code < 300
            if ok:
                try:
                    payload = response.json()
                    ok = isinstance(payload, (dict, list)) and bool(payload)
                except ValueError:
                    ok = False
            return ProbeEvent(
                model_id=model_id,
                tier=tier,
                status_code=response.status_code,
                latency_ms=latency_ms,
                ok=ok,
                error=None if ok else redact_secrets(response.text[:200]),
            )
        except httpx.HTTPError as exc:
            latency_ms = round((time.monotonic() - start) * 1000, 2)
            return ProbeEvent(
                model_id=model_id, tier=tier, status_code=None,
                latency_ms=latency_ms, ok=False, error=redact_secrets(str(exc))[:200],
            )