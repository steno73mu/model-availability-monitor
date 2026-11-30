# Model Availability & Capability Monitor

Offline-first Python CLI for model discovery, probe outcomes, and evidence-backed recommendations.

> **Implementation status:** partial implementation of specification v1.2. See docs/IMPLEMENTATION_STATUS.md for verified gaps. This is not yet a complete v1.2 implementation.

## Safety
- Remote discovery and probes require explicit --online authorization.
- Authorization is checked before storage initialization.
- Consultive commands do not initialize or write the SQLite registry; reads use mode=ro.
- Credentials are redacted before output or persistence.
- Recommendations are advisory only; no Hermes, Claude Code, OpenCode, Codex, or other runtime configuration is read or modified.

## Install
Python 3.11 or newer.
```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
```

## CLI
```bash
model-monitor sync --online
model-monitor probe --online
model-monitor query --status AVAILABLE --json
model-monitor inspect meta/llama-3.1-8b-instruct --json
model-monitor recommend --json
```
JSON is the default output format; --json is accepted explicitly.

| Exit | Meaning |
|---:|---|
| 0 | Success, including STALE_OR_EMPTY recommendation evidence |
| 2 | Invalid or missing model argument |
| 3 | Remote command without --online |
| 4 | Registry missing or empty |

## Tests
```bash
python -m pytest -q
```
Tests use httpx.MockTransport. CI covers Python 3.11, 3.12, and 3.13.

## License
MIT; see LICENSE.
