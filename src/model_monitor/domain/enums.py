"""Canonical taxonomies and availability states for schema v1.2."""

from __future__ import annotations

from enum import Enum


class ModelState(str, Enum):
    NOT_TESTED = "NOT_TESTED"
    NOT_LISTED = "NOT_LISTED"
    NOT_DEPLOYED = "NOT_DEPLOYED"
    UNSUPPORTED_TEST = "UNSUPPORTED_TEST"
    AVAILABLE = "AVAILABLE"
    DEGRADED = "DEGRADED"
    RATE_LIMITED = "RATE_LIMITED"
    AUTH_REQUIRED = "AUTH_REQUIRED"
    UNAVAILABLE = "UNAVAILABLE"
    RETIRED = "RETIRED"


class EvidenceStatus(str, Enum):
    FRESH = "FRESH"
    STALE_OR_EMPTY = "STALE_OR_EMPTY"


class Modality(str, Enum):
    LLM_CHAT = "llm_chat"
    REASONING = "reasoning"
    CODING = "coding"
    VISION = "vision"
    IMAGE_GEN = "image_gen"
    IMAGE_EDIT = "image_edit"
    VIDEO_GEN = "video_gen"
    VIDEO_EDIT = "video_edit"
    AUDIO_GEN = "audio_gen"
    STT = "stt"
    TTS = "tts"
    OCR = "ocr"
    DOC_PROCESSING = "doc_processing"
    EMBEDDINGS = "embeddings"
    RERANKING = "reranking"
    MULTIMODAL = "multimodal"


class ExecutionMode(str, Enum):
    HOSTED_SERVERLESS = "hosted_serverless"
    NIM_CONTAINER_DOWNLOADABLE = "nim_container_downloadable"
    DEDICATED_ENDPOINT = "dedicated_endpoint"
    ASYNC_JOB_POLLING = "async_job_polling"
    UNKNOWN = "unknown"


class Protocol(str, Enum):
    OPENAI_CHAT_V1 = "openai_chat_v1"
    OPENAI_RESPONSES_V1 = "openai_responses_v1"
    OPENAI_EMBEDDINGS_V1 = "openai_embeddings_v1"
    NVIDIA_GENAI_REST = "nvidia_genai_rest"
    NVIDIA_RETRIEVAL_REST = "nvidia_retrieval_rest"
    NVIDIA_OCR_REST = "nvidia_ocr_rest"
    CUSTOM_REST = "custom_rest"
    UNKNOWN = "unknown"


class CapabilityStatus(str, Enum):
    DECLARED = "DECLARED"
    DOCUMENTED = "DOCUMENTED"
    VERIFIED = "VERIFIED"
    DECLARED_UNSUPPORTED = "DECLARED_UNSUPPORTED"
    VERIFIED_UNSUPPORTED = "VERIFIED_UNSUPPORTED"
    UNKNOWN = "UNKNOWN"


class AccessStatus(str, Enum):
    OK = "OK"
    THROTTLED = "THROTTLED"
    UNAUTHORIZED = "UNAUTHORIZED"
    UNKNOWN = "UNKNOWN"


NEGATIVE_STATES = frozenset(
    {
        ModelState.NOT_DEPLOYED,
        ModelState.UNSUPPORTED_TEST,
        ModelState.UNAVAILABLE,
        ModelState.RETIRED,
    }
)
