"""Security guardrails.

Two rules are enforced here:

1. No remote call may happen unless the operator explicitly passes ``--online``
   (``require_online_authorization``).
2. No credential may appear in output (``redact_secrets`` masks NVIDIA API keys
   and Bearer tokens).
"""

from __future__ import annotations

import re
from typing import Any


class OnlineAuthorizationError(RuntimeError):
    """Raised when a remote call is attempted without explicit authorization."""


def require_online_authorization(online: bool) -> None:
    """Block any remote access unless the caller opted in with ``online``.

    Call this *before* creating a connection or client; the guard must be the
    first statement of every method that would touch the network.
    """
    if not online:
        raise OnlineAuthorizationError(
            "remote access denied: pass --online to authorize network calls"
        )


_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    # NVIDIA API keys: nvapi- followed by at least 8 token characters.
    (re.compile(r"nvapi-[A-Za-z0-9_\-]{8,}"), "[REDACTED_NVAPI_KEY]"),
    # Any Bearer token.
    (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9_\-\.]+"), "Bearer [REDACTED]"),
)


def redact_secrets(text: Any) -> Any:
    """Mask known credential shapes in ``text``; other values pass through."""
    if text is None:
        return None
    redacted = str(text)
    for pattern, replacement in _SECRET_PATTERNS:
        redacted = pattern.sub(replacement, redacted)
    return redacted