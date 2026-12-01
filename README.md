# Model Availability & Capability Monitor (v1.2)

Offline-first monitor that tracks which models are actually reachable and usable,
classifying them with an explicit state machine instead of a binary "up/down" flag.

## Design rules

- **No network without authorization.** Every remote call goes through
  `require_online_authorization(online)`; without `--online` the tool refuses to
  emit any request (`OnlineAuthorizationError`).
- **Secrets are never printed.** API keys (`nvapi-*`) and `Bearer` tokens are
  redacted from any text that reaches stdout/stderr.
- **Reads never write.** `query` and `recommend` open the SQLite database with
  `mode=ro` (read-only URI), so they cannot mutate state or credentials.
- **`recommend` never modifies configuration.** It only reads the database and
  reports `config_modified: false`.

## License

This project is licensed under the [MIT License](LICENSE).

## Install

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

## Usage

```bash
model-monitor sync --online      # Tier 0 discovery: GET /v1/models (+ optional catalog)
model-monitor probe --online     # Tier 1/Tier 2 probes with budget + deduplication
model-monitor query --state AVAILABLE
model-monitor inspect meta/llama-3.1-8b-instruct
model-monitor recommend
```

`--online` is mandatory for `sync` and `probe`. Without it, the command fails
before any socket is opened.

## States

`NOT_TESTED`, `NOT_LISTED`, `NOT_DEPLOYED`, `UNSUPPORTED_TEST`, `AVAILABLE`,
`DEGRADED`, `RATE_LIMITED`, `AUTH_REQUIRED`, `UNAVAILABLE`, `RETIRED`.

## Testing

```bash
pytest -v
```

All tests are 100% offline and use `httpx.MockTransport`: the network guard,
credential redaction, SQLite read-only access, score composition and the
end-to-end `recommend` flow are verified without any real endpoint.