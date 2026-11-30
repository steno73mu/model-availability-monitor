# Implementation status — specification v1.2

**v1.2 core implementation is present on the draft PR. This is an MVP, not a fully hardened production deployment.**

## Implemented and covered by tests

- Canonical 16-modality, five-execution-mode, and eight-protocol taxonomies.
- NVIDIA `/v1/models` discovery, configurable optional catalog URL, and local JSON manifest ingestion.
- Tier 1 chat/reasoning, embeddings, and reranking probes; Tier 2 JSON-mode and tool-calling probes are opt-in.
- SQLite WAL, additive idempotent migrations, read-only consultive connections, provenance, capability evidence, access events, and idempotency keys.
- Persistent state transitions, transient failure streaks, Retry-After cooldowns, 24-hour auth suppression, and retirement after three missing syncs.
- 14-day reliability window, five-day half-life, 3-observation minimum, LOW/MEDIUM/HIGH confidence, shrinkage, and account-event exclusions.
- CLI discovery/probe/query/inspect/recommend filters and history output.
- Secret redaction at output and SQLite persistence boundaries.
- Advisory-only recommendation contract; no runtime configuration access or modification.
- CI matrix for Python 3.11, 3.12, and 3.13.
- Separate FastAPI adapter for health, registry, model history, and explicitly authorized Tier 1 probes; startup initializes the SQLite schema additively.
- Provider model IDs containing slashes are supported by detail/history API routes.
- Provider HTTP 410 is classified as `RETIRED`; HTTP 404 is classified as `UNAVAILABLE` for hosted models or `NOT_DEPLOYED` for downloadable NIMs. Provider HTTP status takes precedence over provider-controlled error wording. This remains distinct from an API-level 404 for a model absent from the local registry.

## API integration status

The API adapter is implemented as a separate layer; the CLI core remains the source of discovery and probe logic. Run `model-monitor sync --online` to populate the shared SQLite registry, then start `model-monitor-api`. Hermes can use the loopback HTTP endpoints documented in [API.md](API.md). Automated regression tests cover first-start schema initialization, slash-containing provider IDs, and provider 404/410 outcomes. The latest PR CI run passed on Python 3.11, 3.12, and 3.13 (73 tests reported on Python 3.12). Self-hosted execution is a separate trusted-push check and is not exercised by pull-request runs.

## Remaining hardening / known limits

1. **OS network isolation:** consultive commands use a Python socket guard and SQLite read-only mode. The socket guard is not a security boundary against native extensions or subprocesses. Strict deployments must run the CLI inside an OS/container network namespace.
2. **NVIDIA Build catalog:** the gateway `/v1/models` path is verified. A stable public catalog-list API was not confirmed from published NVIDIA documentation, so catalog discovery requires an operator-supplied `--catalog-url`; no undocumented URL is hardcoded.
3. **Manifest format:** local provider manifests currently support JSON only.
4. **Deployment probing:** downloadable NIM images are classified but are not downloaded or started. They become probeable only when an operator provides a live endpoint.
5. **Adapter coverage:** non-MVP modalities/protocols remain declared and return `UNSUPPORTED_TEST` until an adapter is implemented.
6. **No pricing, dashboard, or MCP server:** intentionally outside this CLI MVP.

## Exit semantics

| Exit | Meaning |
|---:|---|
| 0 | Successful operation, including `STALE_OR_EMPTY` recommendations |
| 2 | Invalid argument or model not found |
| 3 | Remote command attempted without `--online` |
| 4 | Registry missing or empty |

A missing/empty registry returns 4. Existing records without fresh evidence produce `STALE_OR_EMPTY` and exit 0.
