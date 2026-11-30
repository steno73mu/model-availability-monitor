# Changelog

## Unreleased — v1.2 core
### Added
- Canonical 16-modality, five-execution-mode, and eight-protocol taxonomies.
- NVIDIA gateway, configurable catalog URL, and local JSON manifest discovery with source provenance.
- Tier 1 chat/reasoning, embeddings, and reranking adapters; opt-in Tier 2 JSON-mode and tool-calling checks.
- SQLite migrations, idempotent evidence, capability status, access events, inspect history, and recommendation filters.
- Persistent failure streaks, Retry-After cooldowns, auth retry suppression, three-sync retirement, and recovery on reappearance.
- 14-day weighted reliability, five-day half-life, minimum sample count, confidence shrinkage, and state-weighted scores.
- CI matrices for Python 3.11, 3.12, and 3.13 on GitHub-hosted PR jobs and trusted self-hosted push jobs.

### Fixed
- Restore real line breaks in CLI, NVIDIA connector, and SQLite storage source files.
- Correct embeddings protocol routing and chat compatibility.
- Correct transient failure transitions, retirement semantics, and account-event exclusions.
- Redact secrets before writing probe and capability evidence to SQLite.
- Validate CLI arguments before registry initialization.

### Security and documentation
- Keep remote operations behind explicit `--online`.
- Preserve advisory-only recommendations and runtime configuration isolation.
- Document that the in-process socket guard is not a hardened OS network sandbox.
