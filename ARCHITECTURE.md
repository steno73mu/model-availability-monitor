# Architecture

```
src/model_monitor/
├── domain/
│   ├── enums.py          # states, modalities, execution modes, protocols, evidence vocabularies
│   └── schemas.py        # Pydantic discovery, probe, record, and recommendation contracts
├── security/
│   └── sanitizer.py      # explicit online authorization and credential redaction
├── storage/
│   └── sqlite_store.py   # SQLite WAL, additive migrations, provenance, history, read-only queries
├── connectors/
│   └── nvidia.py         # /v1/models, optional Build catalog URL, JSON manifests, probe adapters
├── engine/
│   ├── state_machine.py  # state transition rules and latency thresholds
│   ├── reliability.py    # 14-day weighted score, exclusions, sample confidence
│   ├── prober.py         # budget, TTL, retry suppression, persistence, Tier 2 gating
│   └── recommender.py    # evidence-filtered advisory ranking
└── cli.py                # sync/probe/query/inspect/recommend
```

## Data flow

1. **Discovery:** `sync --online` retrieves the configured NVIDIA `/v1/models` gateway list. An operator may add a Build catalog URL and/or local JSON manifests. Model source, source URI, modality, execution mode, and protocol are persisted.
2. **Classification:** every model maps to one of 16 modalities, one of five execution modes, and one of eight protocol families. Non-MVP protocols remain visible and are not falsely reported as tested.
3. **Probing:** Tier 1 supports chat/reasoning, embeddings, and reranking. Tier 2 JSON-mode and tool-calling checks require explicit opt-in. Probing enforces a time budget, six-hour TTL, deduplication, cooldown, and auth suppression.
4. **State mapping:** valid 2xx responses are AVAILABLE or DEGRADED based on absolute and p95-relative latency. A transient error degrades a previously working model once; a second consecutive error marks it UNAVAILABLE. 429 and 401/403 are separate account-access events. 410 retires a model; downloadable NIM 404 maps to NOT_DEPLOYED.
5. **Reconciliation:** models missing from three consecutive syncs become RETIRED. A reappearing model returns to NOT_TESTED.
6. **Scoring:** reliability uses a 14-day rolling window and five-day half-life. 429/401/403 are excluded. Fewer than three technical observations yield no score; low sample counts shrink toward 0.5.
7. **Storage:** SQLite WAL stores provenance, migrations, probe events, idempotency keys, state streaks, capability evidence, and access events. Consultive reads use `mode=ro`.
8. **Recommendation:** task, required verified capabilities, latency, and evidence age can filter recommendations. Reports are advisory only and never modify runtime configuration.

## Security boundary

- Remote operations are denied unless the operator passes `--online`.
- API credentials come from environment variables and are redacted before output and persistence.
- The monitor never reads or writes Hermes, Claude Code, OpenCode, Codex, or other runtime configuration.
- Python socket blocking and SQLite read-only mode are defense-in-depth. They are not a hardened OS network sandbox; strict isolation must be supplied by the deployment environment.

See [implementation status](docs/IMPLEMENTATION_STATUS.md) for known limits.
