# Implementation status — specification v1.2

**Partial implementation. This repository must not yet be described as v1.2-complete.**

## Corrected here
- Check remote authorization before initializing SQLite.
- Return exit 3 without --online and without creating the database.
- Keep consultive commands read-only; missing/empty registry returns 4.
- Return exit 2 when inspect cannot find the requested model.
- Disable Tier 2 probing by default.
- Accept HTTP 2xx responses and reject invalid success payloads.
- Redact NVIDIA keys, Bearer tokens, and common secret URL query parameters.

## Remaining before full v1.2 conformance
1. Full 16-modality taxonomy, execution modes, protocol taxonomy, and discovery reconciliation.
2. NVIDIA Build catalog URL/fixtures and retrieval/genai/OCR manifest discovery.
3. Explicit chat, reasoning, embeddings, reranking Tier 1 adapters and on-demand JSON-mode/tool-calling Tier 2.
4. Persistent consecutive-failure transitions, dynamic p95 baseline, Retry-After cooldown, auth retry suppression, and three-sync retirement.
5. 14-day reliability window, five-day half-life, minimum N, shrinkage, confidence, and separate account access events.
6. Migrations, idempotency keys, provenance, capability evidence states, and full JSON schema.
7. Remaining CLI flags and task/capability/latency/age filters.
8. Process/container network isolation for consultive commands; SQLite mode=ro alone does not block sockets.
9. Full transition, migration, provider fixture, sanitizer, and filesystem-boundary test coverage.

## Exit semantics
A missing or empty registry returns 4. STALE_OR_EMPTY is a successful recommendation result (0) when records exist but none has fresh evidence.
