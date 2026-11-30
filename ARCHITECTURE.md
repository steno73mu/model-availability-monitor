# Architecture

```
src/model_monitor/
├── domain/
│   ├── enums.py          # ModelState, EvidenceStatus (schema_version "1.2")
│   └── schemas.py        # pydantic models: DiscoveredModel, ProbeEvent, ModelRecord, Recommendation
├── security/
│   └── sanitizer.py      # require_online_authorization() guard + redact_secrets()
├── storage/
│   └── sqlite_store.py   # WAL store; query/recommend open mode=ro via URI
├── connectors/
│   └── nvidia.py         # Tier 0 discovery (/v1/models + catalog), classifier, Tier 1/2 probes
├── engine/
│   ├── state_machine.py  # probe outcome -> ModelState
│   ├── reliability.py    # technical_score (429 and 401/403 excluded)
│   ├── prober.py         # budget + deduplication + persistence
│   └── recommender.py    # evidence_status FRESH | STALE_OR_EMPTY, config_modified: false
└── cli.py                # sync/probe (both --online), query, inspect, recommend
```

## Data flow

1. **Discovery (Tier 0)** — `connectors.nvidia.NVIDIAConnector.discover(online=True)`
   lists `GET /v1/models` and optionally merges a static catalog. Endpoint models
   enter as `NOT_TESTED`; catalog-only models enter as `NOT_LISTED`.
2. **Classification** — `classify_category()` / `classify_protocol()` derive
   (category, protocol) from the model id (chat, embeddings, image, vision,
   safety, rerank, speech, perception), which decides which probe endpoint is used.
3. **Probing (Tier 1/2)** — `engine.prober.Prober.run()` probes each candidate:
   Tier 1 is a minimal request (`max_tokens=1`, or one embedding), Tier 2 is a
   fuller request. The run enforces a time budget and skips models probed within
   the freshness window (deduplication).
4. **State mapping** — `engine.state_machine.classify()` maps each probe event to a
   `ModelState`: `200` → `AVAILABLE`/`DEGRADED` (latency threshold), `429` →
   `RATE_LIMITED`, `401/403` → `AUTH_REQUIRED`, `404/410` → `NOT_DEPLOYED`,
   `400` → `UNSUPPORTED_TEST`, `5xx`/transport errors → `UNAVAILABLE`.
5. **Scoring** — `engine.reliability.technical_score()` averages a latency-derived
   quality over events; `429` and `401/403` are infrastructure/authorization
   signals and are **excluded** from the score (they change the state, not the
   capability score).
6. **Storage** — `storage.sqlite_store.SQLiteStore` (WAL) records events, states,
   scores and `last_probe_at`. `query()` / `recommend()` open the database
   read-only (`file:...?mode=ro`).
7. **Recommendation** — `engine.recommender.Recommender.recommend()` ranks fresh
   candidates by state priority and score, and reports
   `evidence_status: FRESH | STALE_OR_EMPTY` plus `config_modified: false`.
   It never writes anything — not the database, not any configuration file.

## Failure handling

| Condition                     | Behavior                                            |
| ----------------------------- | --------------------------------------------------- |
| remote call without `--online`| `OnlineAuthorizationError` before any socket opens  |
| secret in output text         | redacted (`nvapi-*`, `Bearer ...`)                  |
| probe budget exceeded         | probe loop stops; collected events are persisted    |
| model probed recently         | skipped (deduplication)                             |
| database missing/empty        | `recommend` → `STALE_OR_EMPTY`                      |