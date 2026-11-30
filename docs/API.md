# HTTP API

The HTTP service is a separate adapter over the existing monitor core. The CLI remains supported and unchanged.

## Install and start

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
export MODEL_MONITOR_DB=./monitor.db
model-monitor-api
```

The default bind address is `127.0.0.1:8765`. Keep it loopback-only unless you add an authenticated reverse proxy and network policy. The service does not expose API keys or provider exception text.

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Process health |
| GET | `/models` | List registry entries; optional `state` and `limit` |
| GET | `/models/{model_id}` | Model record |
| GET | `/models/{model_id}/history` | Sanitized probe history |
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

Remote network access is denied unless `online` is explicitly true. A model must already exist in the local registry. The endpoint only performs the existing Tier 1 probe; Tier 2 capability tests remain an explicit CLI workflow in this increment.

## Hermes integration

Configure Hermes to call the loopback HTTP endpoints using its HTTP/API integration. Start with `GET http://127.0.0.1:8765/health` and `GET http://127.0.0.1:8765/models`. Do not expose this unauthenticated development API to the public internet.
