# Model Availability & Capability Monitor

Offline-first Python CLI for discovering NVIDIA model endpoints, recording capability evidence, monitoring availability and producing advisory model recommendations.

**Current status:** v1.2 core is implemented on the open draft PR. Review [the implementation status](docs/IMPLEMENTATION_STATUS.md) for the exact supported surface and remaining hardening limits.

## Safety and privacy

- Remote discovery and probes require explicit `--online` authorization.
- Authorization is checked before SQLite initialization.
- `query`, `inspect`, and `recommend` read SQLite with `mode=ro`.
- Consultive commands also block Python socket creation as defense-in-depth. This is **not** a hardened OS network namespace; use an OS/container sandbox where strict isolation is required.
- API credentials are read from environment variables (for NVIDIA, `NVIDIA_API_KEY`); they are redacted before persistence/output and are never intentionally written to configuration files.
- Recommendations are advisory only: `advisory_only: true`, `config_modified: false`.
- The monitor does not read or modify Hermes, Claude Code, OpenCode, Codex, or other runtime configuration files.

## Requirements and installation

- Python 3.11+
- SQLite (Python standard library)
- NVIDIA API key for hosted endpoint probes

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
export NVIDIA_API_KEY="nvapi-..."
```

## Discovery

```bash
# Discover the NVIDIA /v1/models gateway
model-monitor sync --online

# Optionally merge a NVIDIA Build catalog JSON endpoint
model-monitor sync --online --catalog-url "$NVIDIA_BUILD_CATALOG_URL"

# Add local JSON manifests for retrieval, genai, or CV NIMs
model-monitor sync --online --manifest ./manifests
```

The connector accepts an explicit catalog URL rather than guessing an undocumented NVIDIA Build catalog endpoint. Manifest files may be a single JSON object, a list, or an object containing a `models` array.

## Probing

```bash
# Budgeted Tier 1 checks
model-monitor probe --online --budget 10

# Probe one model
model-monitor probe --online --model meta/llama-3.1-8b-instruct --force

# Explicit Tier 2 capability checks
model-monitor probe --online --tier 2 --capability json_mode
model-monitor probe --online --tier 2 --capability tool_calling
```

Tier 2 is opt-in and only supports chat-compatible endpoints. Other modality/protocol combinations are retained as declared metadata and report `UNSUPPORTED_TEST` until an adapter exists.

## Query, inspect, recommend

```bash
model-monitor query --category embeddings --status AVAILABLE --fresh-only --json
model-monitor inspect meta/llama-3.1-8b-instruct --history-limit 20 --json
model-monitor recommend --task llm_chat --max-age-hours 24 --json
model-monitor recommend --task llm_chat --require-capability json_mode --max-latency-ms 1500
```

All command output is JSON. `--json` is accepted explicitly for scripting consistency.

## Availability states

`NOT_TESTED`, `NOT_LISTED`, `NOT_DEPLOYED`, `UNSUPPORTED_TEST`, `AVAILABLE`, `DEGRADED`, `RATE_LIMITED`, `AUTH_REQUIRED`, `UNAVAILABLE`, `RETIRED`.

The registry persists probe history, idempotency keys, model provenance, capability evidence, access events, retry cooldowns, failure streaks, and three-sync retirement state. Reliability uses a rolling 14-day window, five-day half-life, a minimum of three technical observations, and confidence shrinkage for small samples.

## Tests

```bash
python -m compileall -q src tests
python -m pytest -q
```

CI covers Python 3.11, 3.12, and 3.13. Pull requests run on GitHub-hosted runners; trusted pushes also target the configured self-hosted runner.

## HTTP API and Hermes

A separate FastAPI adapter exposes the local registry and explicit Tier 1 probes without replacing the CLI core. Install with `python -m pip install -e ".[dev]"`, populate the database with `model-monitor sync --online`, then start `model-monitor-api`. The service listens on `127.0.0.1:8765` by default and initializes a fresh SQLite schema on startup. See [docs/API.md](docs/API.md) for endpoints, Hermes integration, and HTTP 404/410 state semantics.

## Known limitations

- The NVIDIA Build catalog endpoint is configurable because an authoritative, stable public listing API was not confirmed in the published NVIDIA documentation. `/v1/models` remains the verified gateway discovery path.
- Local manifest ingestion currently supports JSON.
- Downloadable NIMs are not probed until an operator supplies a live endpoint; no containers are downloaded or started automatically.
- MVP probes cover OpenAI-compatible chat/reasoning, embeddings, and NVIDIA reranking. Other modalities remain `UNSUPPORTED_TEST` until protocol-specific adapters are added.
- Python socket blocking is defense-in-depth, not an OS-level network sandbox.
- Pricing, dashboard, and MCP server are outside this MVP.

## License

MIT; see [LICENSE](LICENSE).
