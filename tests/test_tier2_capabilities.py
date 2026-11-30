import httpx

from model_monitor.connectors.nvidia import NVIDIAConnector


def test_tier2_json_mode_requires_valid_json_response():
    captured = {}
    def handler(request):
        captured["payload"] = __import__("json").loads(request.content)
        return httpx.Response(200, json={
            "choices": [{"message": {"content": "{\"ok\": true}"}}]
        })
    connector = NVIDIAConnector(transport=httpx.MockTransport(handler))
    event = connector.probe(
        "meta/llama-3.1-8b-instruct",
        category="llm_chat",
        online=True,
        tier=2,
        capability="json_mode",
    )
    assert event.ok
    assert captured["payload"]["response_format"] == {"type": "json_object"}


def test_tier2_tool_calling_requires_tool_call_response():
    captured = {}
    def handler(request):
        captured["payload"] = __import__("json").loads(request.content)
        return httpx.Response(200, json={
            "choices": [{"message": {"tool_calls": [{"id": "call_1"}]}}]
        })
    connector = NVIDIAConnector(transport=httpx.MockTransport(handler))
    event = connector.probe(
        "meta/llama-3.1-8b-instruct",
        category="llm_chat",
        online=True,
        tier=2,
        capability="tool_calling",
    )
    assert event.ok
    assert captured["payload"]["tools"][0]["function"]["name"] == "monitor_probe"


def test_rate_limit_retry_after_is_parsed():
    connector = NVIDIAConnector(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(429, headers={"Retry-After": "120"}, json={"error": "limited"})
        )
    )
    event = connector.probe(
        "meta/llama-3.1-8b-instruct", category="llm_chat", online=True
    )
    assert event.status_code == 429
    assert event.retry_after_seconds == 120
