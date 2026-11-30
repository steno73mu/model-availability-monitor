# v1.2 compliance work — implementation notes

Implemented incrementally in this branch: expanded schema metadata fields, SQLite migration ledger and provenance/capability/access-event tables, initial reliability decay/confidence helper, state transition handling, and process-scoped socket blocking around consultive CLI commands.

**Important limitations:** these additions are foundational, not a fully complete provider taxonomy or adapter suite. NVIDIA discovery is still primarily endpoint-list discovery. Catalog retrieval/manifests and all 16 modality-specific adapters remain incomplete; state transitions currently lack persisted streak/cooldown/retirement reconciliation; access events and capability tables need integrated writes and read/report support; process-level socket monkeypatching is defense-in-depth and not OS sandboxing. See backlog.
