# v1.2 remaining implementation backlog

- Complete all modality identifiers and protocol/execution resolver with manifest-based discovery (NVIDIA Build catalog and local/dedicated manifests).
- Implement capability probe adapters and on-demand tier 2, including json mode and tool calling.
- Persist consecutive failure counts, retry-after cooldown, auth retry suppression, retirement after three absent syncs.
- Connect confidence and time-windowed weighted reliability to records and recommender.
- Add source reconciliation, migration rollback strategy and evidence idempotency constraints.
- Network isolation must be enforced by OS sandbox policy for production deployment; Python socket guard is not a hardened sandbox.
