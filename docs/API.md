# HTTP API

The HTTP service is a separate adapter over the existing monitor core. The CLI remains supported and unchanged. The service initializes its SQLite schema additively when the server starts, so a first launch does not fail because the database file or tables are missing.

## Install and start

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
export MODEL_MONITOR_DB=./monitor.db
model-monitor-api
```

The default bind address is `127.0.0.1:8765`. Keep it loopback-only unless you add an authenticated reverse proxy and network policy. The service does not expose API keys or provider exception text.

To populate the registry, run the existing CLI discovery command in the same working directory/database before probing:

```bash
model-monitor sync --online
```

The API can also list an empty registry before the first sync. A probe request only accepts a model already present in the local registry.

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Process health |
| GET | `/models` | List registry entries; optional `state` and `limit` |
| GET | `/models/{model_id}` | Model record; provider IDs containing `/` are supported |
| GET | `/models/{model_id}/history` | Sanitized probe history; provider IDs containing `/` are supported |
| POST | `/probe` | Explicitly authorized Tier 1 provider probe |

Interactive OpenAPI documentation is available at `/docs`; the schema is at `/openapi.json`.

## Probe request

```json
{
  "model_id": "meta/llama-3.1-8b-instruct",
  "online": true,
  "force": false,
  "budget_seconds": 10,
  "capability": "availability"
}
```

Remote network access is denied unless `online` is explicitly true. The endpoint only performs the existing Tier 1 probe; Tier 2 capability tests remain an explicit CLI workflow in this increment.

Provider outcomes are returned inside `probe_events` with the upstream `status_code` and the persisted monitor `state`:

| Provider response | Monitor state |
|---|---|
| HTTP 410 | `RETIRED` |
| HTTP 404 for a hosted model | `UNAVAILABLE` (the provider does not expose that model/path) |
| HTTP 404 for a downloadable NIM | `NOT_DEPLOYED` |
| HTTP 401/403 | `AUTH_REQUIRED` |
| HTTP 429 | `RATE_LIMITED` |

This is distinct from an API-level HTTP 404, which means the requested model is not present in the local registry. A provider HTTP 404/410 does not turn the API request into an HTTP error: it is a completed probe with a recorded provider outcome.

## Hermes integration

Configure Hermes to call the loopback HTTP endpoints using its HTTP/API integration. Start with:

- `GET http://127.0.0.1:8765/health`
- `GET http://127.0.0.1:8765/models`
- `GET http://127.0.0.1:8765/models/meta/llama-3.1-8b-instruct`
- `POST http://127.0.0.1:8765/probe` with the JSON body above

Do not expose this unauthenticated development API to the public internet.