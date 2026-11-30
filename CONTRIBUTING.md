# Contributing

Python 3.11+. Install with python -m pip install -e ".[dev]" and run python -m pytest -q.

- Only sync and probe may access providers, and only with explicit --online.
- Tests must use mocked transports and never contact real provider endpoints.
- Never commit API keys, bearer tokens, or private endpoint credentials.
- Consultive commands must retain read-only SQLite access.
- Add regression tests for behavior changes.
- Never read or modify Hermes, Claude Code, OpenCode, Codex, or other runtime configuration. Recommendations are advisory only.

Pull requests must report actual test evidence, limitations, and compatibility impact.
