# v1.2 implementation notes

Implemented on the draft PR branch:

- Canonical model modality, execution-mode, protocol, availability-state, capability-evidence, and access-status taxonomies.
- NVIDIA gateway discovery, optional operator-supplied Build catalog URL, and local JSON manifest discovery.
- Minimal Tier 1 adapters for chat/reasoning, embeddings, and reranking; explicit Tier 2 JSON-mode and tool-calling checks.
- SQLite WAL registry with additive migrations, source provenance, idempotent probe evidence, capability evidence, access-event records, and inspect history.
- Persisted failure streaks, first-transient degradation for previously working models, second-failure unavailability, Retry-After cooldown, 24-hour auth suppression, and retirement after three missing syncs.
- Rolling reliability calculations over 14 days with a five-day half-life, account-event exclusions, minimum sample size, confidence shrinkage, and state-weighted technical scores.
- CLI flags for provider, catalog URL, local manifests, tier, model selection, capability, budget, force, category/status/freshness, history, task, capability requirements, latency, and evidence age.
- Consultive SQLite reads use `mode=ro`; the socket guard remains defense-in-depth, not an OS sandbox.

The current status and outstanding hardening limits are maintained in [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md).
