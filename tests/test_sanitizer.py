"""Credentials must never reach stdout/stderr."""

from __future__ import annotations

from model_monitor.security.sanitizer import redact_secrets


def test_nvidia_api_key_is_masked():
    text = "header X-NVIDIA: nvapi-Ab3dEf9hK0lMn1pQ7rS5tUvW2xYz"
    redacted = redact_secrets(text)
    assert "nvapi-" not in redacted
    assert "[REDACTED_NVAPI_KEY]" in redacted


def test_bearer_token_is_masked_case_insensitive():
    redacted = redact_secrets("authorization: bearer abcDEF123.456-ghi_jkl")
    assert "abcDEF123" not in redacted
    assert "Bearer [REDACTED]" in redacted or "bearer [REDACTED]" in redacted


def test_clean_text_is_untouched():
    text = "model meta/llama-3.1-8b-instruct is AVAILABLE with score 0.97"
    assert redact_secrets(text) == text


def test_none_passes_through():
    assert redact_secrets(None) is None


def test_error_text_from_probe_is_redacted():
    # Simulated connector error text containing an echoed credential.
    error = '401 Unauthorized for token "Bearer nvapi-TopSecret12345"'
    redacted = redact_secrets(error)
    assert "nvapi-TopSecret12345" not in redacted
    assert "TopSecret" not in redacted

def test_secret_query_parameters_are_redacted():
    redacted = redact_secrets("https://example.invalid/api?token=superSecretValue&model=demo")
    assert "superSecretValue" not in redacted
    assert "token=[REDACTED]" in redacted
    assert "model=demo" in redacted
