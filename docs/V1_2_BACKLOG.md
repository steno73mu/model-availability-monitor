# v1.2 hardening backlog

The v1.2 CLI core is implemented. The following items remain intentionally visible rather than being represented as completed:

1. Add an OS/container network namespace wrapper for strict offline commands; the in-process socket guard is defense-in-depth only.
2. Integrate an NVIDIA Build catalog listing only after NVIDIA documents a stable public API and response contract. Until then use `--catalog-url` with an operator-verified endpoint.
3. Add YAML manifest support only if required; JSON is the current manifest contract.
4. Add modality-specific adapters beyond chat/reasoning, embeddings, and reranking, with fixtures for each provider protocol.
5. Add managed downloadable-NIM lifecycle support only behind explicit operator consent and a separate security review.
6. Consider pricing metadata, dashboard, and MCP server as separate future projects.

Do not weaken offline authorization, secret redaction, evidence freshness, idempotency, or advisory-only guarantees to close this backlog.
