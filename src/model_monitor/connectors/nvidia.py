"""NVIDIA connector: Tier 0 discovery, category/protocol classification, probes.

Every public method calls :func:`require_online_authorization` *before* building
a client, so nothing touches the network unless the operator passed ``--online``.
For tests the constructor accepts an ``httpx`` transport (e.g.
``httpx.MockTransport``), which keeps the suite 100% offline.
"""

from __future__ import annotations

import json
import os
import time
from email.utils import parsedate_to_datetime
from collections.abc import Iterable
from pathlib import Path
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
_EXECUTION_MODES = {
    "hosted_serverless", "nim_container_downloadable", "dedicated_endpoint",
    "async_job_polling", "unknown",
}


def _execution_mode(value: object, default: str = "unknown") -> str:
    candidate = str(value or default)
    return candidate if candidate in _EXECUTION_MODES else default


# All 16 canonical modalities and their supported protocol families.
_MODALITY_RULES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("embed",), "embeddings"),
    (("rerank",), "reranking"),
    (("image-edit", "inpaint", "outpaint"), "image_edit"),
    (("flux", "sdxl", "diffusion", "image-gen"), "image_gen"),
    (("video-edit",), "video_edit"),
    (("video", "wan-", "cosmos"), "video_gen"),
    (("audio-gen", "musicgen", "audio-generation"), "audio_gen"),
    (("asr", "whisper", "parakeet", "transcribe", "speech-to-text"), "stt"),
    (("tts", "magpie", "text-to-speech"), "tts"),
    (("ocr",), "ocr"),
    (("doc", "document", "nv-ingest"), "doc_processing"),
    (("vision", "vila", "paligemma", "vlm"), "vision"),
    (("reason", "think", "r1", "o1-"), "reasoning"),
    (("code", "coder", "starcoder", "deepseek-coder"), "coding"),
    (("multimodal",), "multimodal"),
)

_PROTOCOL_BY_MODALITY = {
    "chat": "openai_chat_v1",
    "llm-chat": "openai_chat_v1",
    "llm_chat": "openai_chat_v1",
    "reasoning": "openai_chat_v1",
    "coding": "openai_chat_v1",
    "vision": "openai_chat_v1",
    "embeddings": "openai_embeddings_v1",
    "reranking": "nvidia_retrieval_rest",
    "ocr": "nvidia_ocr_rest",
    "doc_processing": "nvidia_ocr_rest",
    "image_gen": "nvidia_genai_rest",
    "image_edit": "nvidia_genai_rest",
    "video_gen": "nvidia_genai_rest",
    "video_edit": "nvidia_genai_rest",
    "audio_gen": "nvidia_genai_rest",
    "stt": "nvidia_genai_rest",
    "tts": "nvidia_genai_rest",
    "multimodal": "nvidia_genai_rest",
}


def classify_category(model_id: str) -> str:
    """Resolve a provider model identifier to one of the 16 v1.2 modalities."""
    lowered = model_id.lower()
    for keywords, modality in _MODALITY_RULES:
        if any(keyword in lowered for keyword in keywords):
            return modality
    return "llm_chat"


def classify_protocol(category: str | None) -> str:
    """Resolve a modality to its canonical v1.2 protocol identifier."""
    return _PROTOCOL_BY_MODALITY.get(category or "llm_chat", "unknown")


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
        self,
        *,
        online: bool,
        catalog: Iterable[dict[str, Any]] | None = None,
        catalog_url: str | None = None,
        manifest_paths: Iterable[str | Path] | None = None,
    ) -> list[DiscoveredModel]:
        """Tier 0 discovery from the gateway and an optional NVIDIA Build catalog."""
        require_online_authorization(online)
        discovered: dict[str, DiscoveredModel] = {}
        with self._client() as client:
            endpoint_response = client.get(
                os.environ.get("NVIDIA_MODELS_URL", "/v1/models")
            )
            endpoint_response.raise_for_status()
            endpoint_payload = endpoint_response.json()
            catalog_payload: dict[str, Any] = {}
            build_url = catalog_url or os.environ.get("NVIDIA_BUILD_CATALOG_URL")
            if build_url:
                catalog_response = client.get(build_url)
                catalog_response.raise_for_status()
                catalog_payload = catalog_response.json()
        for item in endpoint_payload.get("data", []):
            if isinstance(item, dict) and item.get("id"):
                model_id = str(item["id"])
                modality = classify_category(model_id)
                discovered[model_id] = DiscoveredModel(
                    model_id=model_id, source="endpoint", category=modality,
                    modality=modality, protocol=classify_protocol(modality),
                    execution_mode=_execution_mode(item.get("execution_mode"), "hosted_serverless"),
                    source_uri=os.environ.get("NVIDIA_MODELS_URL", self.base_url + "/v1/models"),
                    metadata={k: v for k, v in item.items() if k != "id"},
                )
        catalog_items = list(catalog or [])
        if catalog_payload:
            catalog_items.extend(
                item for item in (
                    catalog_payload.get("data")
                    or catalog_payload.get("models")
                    or catalog_payload.get("results")
                    or []
                ) if isinstance(item, dict)
            )
        for entry in catalog_items:
            model_id = str(entry.get("id") or entry.get("model_id") or entry.get("name") or "")
            if model_id and model_id not in discovered:
                modality = classify_category(model_id)
                discovered[model_id] = DiscoveredModel(
                    model_id=model_id, source="catalog", category=modality,
                    modality=modality, protocol=classify_protocol(modality),
                    execution_mode=_execution_mode(entry.get("execution_mode")),
                    source_uri=build_url if catalog_payload else None,
                    metadata={k: v for k, v in entry.items() if k not in {"id", "model_id", "name"}},
                )
        paths = list(manifest_paths or [])
        configured_paths = os.environ.get("NVIDIA_MANIFEST_PATHS", "")
        if configured_paths:
            paths.extend(path for path in configured_paths.split(os.pathsep) if path)
        for raw_path in paths:
            manifest_path = Path(raw_path).expanduser()
            files = sorted(manifest_path.glob("*.json")) if manifest_path.is_dir() else [manifest_path]
            for manifest_file in files:
                if not manifest_file.is_file():
                    continue
                try:
                    document = json.loads(manifest_file.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError) as exc:
                    raise ValueError(f"invalid NVIDIA manifest: {manifest_file}") from exc
                entries = document if isinstance(document, list) else (
                    document.get("models", [document]) if isinstance(document, dict) else []
                )
                for entry in entries:
                    if not isinstance(entry, dict):
                        continue
                    model_id = str(entry.get("model_id") or entry.get("id") or entry.get("name") or "")
                    if not model_id or model_id in discovered:
                        continue
                    modality = str(entry.get("modality") or classify_category(model_id))
                    if modality not in _PROTOCOL_BY_MODALITY:
                        modality = classify_category(model_id)
                    protocol = str(entry.get("protocol") or classify_protocol(modality))
                    if protocol not in {
                        "openai_chat_v1", "openai_responses_v1", "openai_embeddings_v1",
                        "nvidia_genai_rest", "nvidia_retrieval_rest", "nvidia_ocr_rest",
                        "custom_rest", "unknown",
                    }:
                        protocol = classify_protocol(modality)
                    safe_metadata = {
                        key: entry[key] for key in ("provider", "api_version", "description", "service_type")
                        if key in entry
                    }
                    discovered[model_id] = DiscoveredModel(
                        model_id=model_id,
                        source="manifest",
                        category=modality,
                        modality=modality,
                        protocol=protocol,
                        execution_mode=_execution_mode(entry.get("execution_mode")),
                        source_uri=str(manifest_file),
                        metadata=safe_metadata,
                    )
        return list(discovered.values())

    # ------------------------------------------------------------------ probes
    def _probe_request(
        self, protocol: str, model_id: str, tier: int, capability: str = "availability"
    ) -> tuple[str, dict[str, Any]] | None:
        if protocol == "openai_chat_v1":
            payload: dict[str, Any] = {
                "model": model_id,
                "messages": [{"role": "user", "content": "Return the word pong."}],
                "max_tokens": (16 if "reason" in model_id.lower() else 1) if tier == 1 else 64,
                "temperature": 0,
            }
            if tier >= 2 and capability == "json_mode":
                payload["messages"] = [{"role": "user", "content": 'Return JSON: {"ok": true}'}]
                payload["response_format"] = {"type": "json_object"}
            elif tier >= 2 and capability == "tool_calling":
                payload["tools"] = [{
                    "type": "function",
                    "function": {
                        "name": "monitor_probe",
                        "description": "Return a fixed health-check result",
                        "parameters": {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]},
                    },
                }]
                payload["tool_choice"] = "auto"
            return "/v1/chat/completions", payload
        if protocol == "openai_embeddings_v1":
            return ("/v1/embeddings", {"model": model_id, "input": "ping" if tier == 1 else ["ping", "pong"]})
        if protocol == "nvidia_retrieval_rest":
            return ("/v1/rerank", {"model": model_id, "query": "ping", "documents": ["ping"]})
        return None  # UNSUPPORTED_TEST

    def probe(
        self, model_id: str, *, category: str | None, online: bool, tier: int = 1,
        capability: str = "availability"
    ) -> ProbeEvent:
        """Probe a single model (Tier 1 minimal, Tier 2 fuller)."""
        require_online_authorization(online)
        protocol = classify_protocol(category)
        request = self._probe_request(protocol, model_id, tier, capability)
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
                    if ok and capability == "json_mode":
                        try:
                            content = payload["choices"][0]["message"]["content"]
                            json.loads(content)
                        except (KeyError, IndexError, TypeError, ValueError):
                            ok = False
                    elif ok and capability == "tool_calling":
                        try:
                            tool_calls = payload["choices"][0]["message"].get("tool_calls")
                            ok = isinstance(tool_calls, list) and bool(tool_calls)
                        except (KeyError, IndexError, TypeError):
                            ok = False
                except ValueError:
                    ok = False
            retry_after = response.headers.get("Retry-After")
            retry_after_seconds = None
            if retry_after:
                try:
                    retry_after_seconds = max(0.0, float(retry_after))
                except ValueError:
                    try:
                        retry_at = parsedate_to_datetime(retry_after)
                        retry_after_seconds = max(0.0, retry_at.timestamp() - time.time())
                    except (TypeError, ValueError, OverflowError):
                        retry_after_seconds = None
            return ProbeEvent(
                model_id=model_id,
                tier=tier,
                status_code=response.status_code,
                latency_ms=latency_ms,
                ok=ok,
                error=None if ok else redact_secrets(response.text[:200]),
                retry_after_seconds=retry_after_seconds,
                capability=capability,
            )
        except httpx.HTTPError as exc:
            latency_ms = round((time.monotonic() - start) * 1000, 2)
            return ProbeEvent(
                model_id=model_id, tier=tier, status_code=None,
                latency_ms=latency_ms, ok=False, error=redact_secrets(str(exc))[:200],
            )