"""Offline-first CLI with explicit authorization for remote operations."""

from __future__ import annotations

import argparse
import json
import os
import socket
import sqlite3
import sys
from contextlib import contextmanager
from pathlib import Path

from .connectors.nvidia import NVIDIAConnector, classify_category, classify_protocol
from .domain.enums import Modality, ModelState
from .domain.schemas import SCHEMA_VERSION, DiscoveredModel
from .engine.prober import Prober
from .engine.recommender import Recommender
from .security.sanitizer import OnlineAuthorizationError, redact_secrets
from .storage.sqlite_store import DEFAULT_FRESH_WINDOW_SECONDS, SQLiteStore

DEFAULT_DB = os.environ.get("MODEL_MONITOR_DB", "monitor.db")
EXIT_OK = 0
EXIT_INVALID_ARGUMENT = 2
EXIT_NETWORK_AUTHORIZATION_REQUIRED = 3
EXIT_REGISTRY_NOT_INITIALIZED = 4


class NetworkDisabledError(RuntimeError):
    """Raised when consultive commands attempt to create a network socket."""


@contextmanager
def offline_guard():
    """Defense-in-depth socket guard; production isolation must also use OS policy."""
    original_socket, original_create_connection = socket.socket, socket.create_connection

    def denied(*args, **kwargs):
        raise NetworkDisabledError("network disabled in consultive command")

    socket.socket = denied
    socket.create_connection = denied
    try:
        yield
    finally:
        socket.socket = original_socket
        socket.create_connection = original_create_connection


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="model-monitor",
        description="Offline-first model availability and capability monitor",
    )
    parser.add_argument("--db", default=DEFAULT_DB)
    sub = parser.add_subparsers(dest="command", required=True)

    sync = sub.add_parser("sync", help="discover NVIDIA models")
    sync.add_argument("--provider", choices=["nvidia-build"], default="nvidia-build")
    sync.add_argument("--catalog-url")
    sync.add_argument("--manifest", action="append", default=[])
    sync.add_argument("--online", action="store_true")
    sync.add_argument("--json", action="store_true")

    probe = sub.add_parser("probe", help="probe model availability/capabilities")
    probe.add_argument("--provider", choices=["nvidia-build"], default="nvidia-build")
    probe.add_argument("--model")
    probe.add_argument("--tier", type=int, choices=[1, 2], default=1)
    probe.add_argument("--capability", choices=["json_mode", "tool_calling"])
    probe.add_argument("--budget", "--budget-seconds", dest="budget_seconds", type=float, default=10.0)
    probe.add_argument("--force", action="store_true")
    probe.add_argument("--online", action="store_true")
    probe.add_argument("--json", action="store_true")

    query = sub.add_parser("query", help="list discovered models")
    query.add_argument("--provider", choices=["nvidia-build"], default="nvidia-build")
    query.add_argument("--category", choices=[item.value for item in Modality])
    query.add_argument("--state", "--status", dest="state", choices=[item.value for item in ModelState])
    query.add_argument("--fresh-only", action="store_true")
    query.add_argument("--limit", type=int, default=50)
    query.add_argument("--json", action="store_true")

    inspect = sub.add_parser("inspect", help="inspect a model and its probe history")
    inspect.add_argument("model_id")
    inspect.add_argument("--history-limit", type=int, default=20)
    inspect.add_argument("--json", action="store_true")

    recommend = sub.add_parser("recommend", help="rank advisory model candidates")
    recommend.add_argument("--task", choices=[item.value for item in Modality])
    recommend.add_argument("--require-capability", action="append", default=[])
    recommend.add_argument("--max-latency-ms", type=float)
    recommend.add_argument("--max-age-hours", type=float, default=24.0)
    recommend.add_argument("--limit", type=int, default=10)
    recommend.add_argument("--json", action="store_true")
    return parser


def _print(payload: object) -> None:
    print(redact_secrets(json.dumps(payload, indent=2, default=str)))


def _cmd_sync(args: argparse.Namespace, store: SQLiteStore) -> int:
    models = NVIDIAConnector().discover(
        online=args.online,
        catalog_url=args.catalog_url,
        manifest_paths=args.manifest,
    )
    for model in models:
        if model.source == "catalog":
            state = ModelState.NOT_LISTED
        elif model.execution_mode == "nim_container_downloadable":
            state = ModelState.NOT_DEPLOYED
        else:
            state = ModelState.NOT_TESTED
        source_uri = model.source_uri or args.catalog_url or os.environ.get("NVIDIA_MODELS_URL") or "https://integrate.api.nvidia.com/v1/models"
        source_id = store.record_source(model.source, source_uri)
        store.upsert_model(
            model.model_id,
            model.category or classify_category(model.model_id),
            str(model.protocol),
            state,
            modality=str(model.modality),
            execution_mode=str(model.execution_mode),
            provider=args.provider,
            source_type=model.source,
            source_uri=source_uri,
            source_id=source_id,
        )
    reconciliation = store.reconcile_sync({model.model_id for model in models})
    _print({
        "command": "sync",
        "provider": args.provider,
        "discovered": len(models),
        "endpoint_models": sum(model.source == "endpoint" for model in models),
        "catalog_only_models": sum(model.source == "catalog" for model in models),
        "manifest_models": sum(model.source == "manifest" for model in models),
        "retired_after_missing_syncs": reconciliation["retired"],
        "reappeared_models": reconciliation["reappeared"],
        "schema_version": SCHEMA_VERSION,
    })
    return EXIT_OK


def _cmd_probe(args: argparse.Namespace, store: SQLiteStore) -> int:
    if args.tier == 2 and not args.capability:
        print("error: Tier 2 requires --capability json_mode|tool_calling", file=sys.stderr)
        return EXIT_INVALID_ARGUMENT
    if args.tier == 1 and args.capability:
        print("error: --capability is only valid with --tier 2", file=sys.stderr)
        return EXIT_INVALID_ARGUMENT

    records = store.query(limit=100_000)
    candidates = {
        ModelState.NOT_TESTED,
        ModelState.NOT_DEPLOYED,
        ModelState.UNSUPPORTED_TEST,
        ModelState.AVAILABLE,
        ModelState.DEGRADED,
        ModelState.RATE_LIMITED,
        ModelState.UNAVAILABLE,
    }
    targets = [
        DiscoveredModel(
            model_id=record.model_id,
            category=record.category or record.modality,
            modality=record.modality,
            protocol=classify_protocol(record.modality or record.category),
            execution_mode=record.execution_mode,
        )
        for record in records
        if record.state in candidates and (not args.model or record.model_id == args.model)
    ]
    if args.model and not targets:
        print(f"error: model not found in registry: {args.model}", file=sys.stderr)
        return EXIT_INVALID_ARGUMENT

    prober = Prober(
        NVIDIAConnector(),
        store,
        budget_seconds=args.budget_seconds,
        tier2_enabled=args.tier == 2,
    )
    events = prober.run(
        targets,
        online=args.online,
        force=args.force,
        tier=args.tier,
        capability=args.capability or "availability",
    )
    _print({
        "command": "probe",
        "tier": args.tier,
        "capability": args.capability or "availability",
        "probe_events": len(events),
        "models": sorted({event.model_id for event in events}),
    })
    return EXIT_OK


def _cmd_query(args: argparse.Namespace, store: SQLiteStore) -> int:
    records = store.query(
        state=ModelState(args.state) if args.state else None,
        limit=args.limit,
    )
    if args.category:
        records = [
            record for record in records
            if record.modality == args.category or record.category == args.category
        ]
    if args.fresh_only:
        records = [record for record in records if record.evidence_status.value == "FRESH"]
    _print({
        "command": "query",
        "provider": args.provider,
        "count": len(records),
        "records": [record.model_dump(mode="json") for record in records],
    })
    return EXIT_OK


def _cmd_inspect(args: argparse.Namespace, store: SQLiteStore) -> int:
    record = store.get_model(args.model_id)
    if record is None:
        _print({"command": "inspect", "model_id": args.model_id, "found": False})
        return EXIT_INVALID_ARGUMENT
    _print({
        "command": "inspect",
        "found": True,
        "record": record.model_dump(mode="json"),
        "history": store.history(args.model_id, args.history_limit),
    })
    return EXIT_OK


def _cmd_recommend(args: argparse.Namespace, store: SQLiteStore) -> int:
    report = Recommender(
        store,
        fresh_within_seconds=int(args.max_age_hours * 3600),
        limit=args.limit,
    ).recommend(
        task=args.task,
        require_capabilities=args.require_capability,
        max_latency_ms=args.max_latency_ms,
    )
    _print({"command": "recommend", "report": report.model_dump(mode="json")})
    return EXIT_OK


_HANDLERS = {
    "sync": _cmd_sync,
    "probe": _cmd_probe,
    "query": _cmd_query,
    "inspect": _cmd_inspect,
    "recommend": _cmd_recommend,
}


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command in ("sync", "probe") and not args.online:
        print("error: remote access denied; pass --online", file=sys.stderr)
        return EXIT_NETWORK_AUTHORIZATION_REQUIRED
    if args.command == "probe":
        if args.budget_seconds < 0 or (args.tier == 2 and not args.capability) or (args.tier == 1 and args.capability):
            print("error: invalid probe budget/tier/capability combination", file=sys.stderr)
            return EXIT_INVALID_ARGUMENT
    if args.command == "query" and args.limit < 1:
        print("error: --limit must be at least 1", file=sys.stderr)
        return EXIT_INVALID_ARGUMENT
    if args.command == "inspect" and args.history_limit < 0:
        print("error: --history-limit cannot be negative", file=sys.stderr)
        return EXIT_INVALID_ARGUMENT
    if args.command == "recommend" and (
        args.limit < 1 or args.max_age_hours <= 0
        or (args.max_latency_ms is not None and args.max_latency_ms <= 0)
    ):
        print("error: invalid recommendation limit, age, or latency bound", file=sys.stderr)
        return EXIT_INVALID_ARGUMENT

    store = SQLiteStore(args.db)
    try:
        if args.command in ("sync", "probe"):
            store.init_schema()
        else:
            try:
                initialized = Path(args.db).is_file() and bool(store.query(limit=1))
            except sqlite3.Error:
                initialized = False
            if not initialized:
                print("error: registry missing or empty; run sync --online first", file=sys.stderr)
                return EXIT_REGISTRY_NOT_INITIALIZED

        if args.command in ("query", "inspect", "recommend"):
            with offline_guard():
                return _HANDLERS[args.command](args, store)
        return _HANDLERS[args.command](args, store)
    except OnlineAuthorizationError as exc:
        print(redact_secrets(f"error: {exc}"), file=sys.stderr)
        return EXIT_NETWORK_AUTHORIZATION_REQUIRED


if __name__ == "__main__":
    raise SystemExit(main())
