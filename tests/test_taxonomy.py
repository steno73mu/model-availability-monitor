from model_monitor.connectors.nvidia import classify_category, classify_protocol
from model_monitor.domain.enums import ExecutionMode, Modality, Protocol


def test_all_sixteen_modalities_are_declared():
    assert {item.value for item in Modality} == {
        "llm_chat", "reasoning", "coding", "vision", "image_gen", "image_edit",
        "video_gen", "video_edit", "audio_gen", "stt", "tts", "ocr",
        "doc_processing", "embeddings", "reranking", "multimodal",
    }


def test_modality_protocol_mapping_is_canonical():
    expected = {
        "llm_chat": Protocol.OPENAI_CHAT_V1.value,
        "reasoning": Protocol.OPENAI_CHAT_V1.value,
        "coding": Protocol.OPENAI_CHAT_V1.value,
        "vision": Protocol.OPENAI_CHAT_V1.value,
        "embeddings": Protocol.OPENAI_EMBEDDINGS_V1.value,
        "reranking": Protocol.NVIDIA_RETRIEVAL_REST.value,
        "ocr": Protocol.NVIDIA_OCR_REST.value,
        "doc_processing": Protocol.NVIDIA_OCR_REST.value,
        "image_gen": Protocol.NVIDIA_GENAI_REST.value,
        "image_edit": Protocol.NVIDIA_GENAI_REST.value,
        "video_gen": Protocol.NVIDIA_GENAI_REST.value,
        "video_edit": Protocol.NVIDIA_GENAI_REST.value,
        "audio_gen": Protocol.NVIDIA_GENAI_REST.value,
        "stt": Protocol.NVIDIA_GENAI_REST.value,
        "tts": Protocol.NVIDIA_GENAI_REST.value,
        "multimodal": Protocol.NVIDIA_GENAI_REST.value,
    }
    assert {m: classify_protocol(m) for m in expected} == expected


def test_known_model_identifiers_map_to_modalities():
    assert classify_category("nvidia/nv-embedqa-e5-v5") == "embeddings"
    assert classify_category("nvidia/nemotron-reasoning") == "reasoning"
    assert classify_category("meta/llama-3.1-8b-instruct") == "llm_chat"
    assert classify_category("nvidia/llama-3.2-vision") == "vision"
    assert classify_category("nvidia/flux.1-dev") == "image_gen"
    assert classify_category("nvidia/parakeet-ctc") == "stt"
    assert classify_category("nvidia/nemoretriever-rerank") == "reranking"


def test_execution_modes_are_closed_taxonomy():
    assert {item.value for item in ExecutionMode} == {
        "hosted_serverless", "nim_container_downloadable", "dedicated_endpoint",
        "async_job_polling", "unknown",
    }
