"""Command line interface.

    model-monitor sync --online      Tier 0 discovery (requires --online)
    model-monitor probe --online     Tier 1/2 probes (requires --online)
    model-monitor query [--state S] [--limit N]
    model-monitor inspect MODEL_ID
    model-monitor recommend [--limit N] [--fresh-within-seconds S]

``sync`` and ``probe`` refuse to run without ``--online``; ``query``, ``inspect``
and ``recommend`` are offline and open the database read-only. All output passes
through ``redact_secrets`` so credentials never reach the terminal.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from .connectors.nvidia import NVIDIAConnector, classify_category, classify_protocol
from .domain.enums import ModelState
from .domain.schemas import SCHEMA_VERSION, DiscoveredModel
from .engine.prober import Prober
from .engine.recommender import Recommender
from .security.sanitizer import OnlineAuthorizationError, redact_secrets
from .storage.sqlite_store import DEFAULT_FRESH_WINDOW_SECONDS, SQLiteStore

DEFAULT_DB = os.environ.get("MODEL_MONITOR_DB", "monitor.db")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="model-monitor",
        description="Model Availability & Capability Monitor (offline-first)",
    )
    parser.add_argument(
        "--db",
        default=DEFAULT_DB,
        help=f"SQLite database path (default: {DEFAULT_DB})",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sync = sub.add_parser("sync", help="Tier 0 discovery from /v1/models")
    sync.add_argument(
        "--online",
        action="store_true",
        help="authorize remote discovery (mandatory: without it nothing is sent)",
    )

    probe = sub.add_parser("probe", help="Tier 1/Tier 2 probes (budgeted, deduplicated)")
    probe.add_argument(
        "--online",
        action="store_true",
        help="authorize remote probes (mandatory: without it nothing is sent)",
    )
    probe.add_argument("--budget-seconds", type=float, default=60.0)

    query = sub.add_parser("query", help="list stored model records (read-only)")
    query.add_argument(
        "--state",
        choices=[s.value for s in ModelState],
        default=None,
        help="only show models in this state",
    )
    query.add_argument("--limit", type=int, default=50)

    inspect = sub.add_parser("inspect", help="show a single model record (read-only)")
    inspect.add_argument("model_id")

    recommend = sub.add_parser(
        "recommend", help="ranked candidates from fresh evidence (read-only)"
    )
    recommend.add_argument("--limit", type=int, default=10)
    recommend.add_argument(
        "--fresh-within-seconds",
        type=int,
        default=DEFAULT_FRESH_WINDOW_SECONDS,
    )
    return parser


def _print(payload: object) -> None:
    print(redact_secrets(json.dumps(payload, indent=2, default=str)))


def _cmd_sync(args, store: SQLiteStore) -> int:
    connector = NVIDIAConnector()
    discovered = connector.discover(online=args.online)
    for model in discovered:
        initial_state = (
            ModelState.NOT_TESTED
            if model.source == "endpoint"
            else ModelState.NOT_LISTED
        )
        store.upsert_model(
            model.model_id,
            model.category or classify_category(model.model_id),
            model.protocol or classify_protocol(model.category),
            initial_state,
        )
    _print(
        {
            "command": "sync",
            "discovered": len(discovered),
            "schema_version": SCHEMA_VERSION,
        }
    )
    return 0


def _cmd_probe(args, store: SQLiteStore) -> int:
    connector = NVIDIAConnector()
    prober = Prober(connector, store, budget_seconds=args.budget_seconds)
    targets = [
        DiscoveredModel(model_id=record.model_id, category=record.category)
        for record in store.query(limit=100_000)
        if record.state
        in (
            ModelState.NOT_TESTED,
            ModelState.NOT_DEPLOYED,
            ModelState.UNSUPPORTED_TEST,
            ModelState.AVAILABLE,
            ModelState.DEGRADED,
            ModelState.RATE_LIMITED,
            ModelState.UNAVAILABLE,
        )
    ]
    events = prober.run(targets, online=args.online)
    _print(
        {
            "command": "probe",
            "probe_events": len(events),
            "models": sorted({event.model_id for event in events}),
        }
    )
    return 0


def _cmd_query(args, store: SQLiteStore) -> int:
    records = store.query(
        state=ModelState(args.state) if args.state else None, limit=args.limit
    )
    _print(
        {
            "command": "query",
            "count": len(records),
            "records": [r.model_dump(mode="json") for r in records],
        }
    )
    return 0


def _cmd_inspect(args, store: SQLiteStore) -> int:
    record = store.get_model(args.model_id)
    if record is None:
        _print({"command": "inspect", "model_id": args.model_id, "found": False})
        return 1
    _print(
        {"command": "inspect", "found": True, "record": record.model_dump(mode="json")}
    )
    return 0


def _cmd_recommend(args, store: SQLiteStore) -> int:
    report = Recommender(
        store, fresh_within_seconds=args.fresh_within_seconds, limit=args.limit
    ).recommend()
    payload = report.model_dump(mode="json")
    _print({"command": "recommend", "report": payload})
    return 0


_HANDLERS = {
    "sync": _cmd_sync,
    "probe": _cmd_probe,
    "query": _cmd_query,
    "inspect": _cmd_inspect,
    "recommend": _cmd_recommend,
}


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    store = SQLiteStore(args.db)
    try:
        if args.command in ("sync", "probe"):
            store.init_schema()
        return _HANDLERS[args.command](args, store)
    except OnlineAuthorizationError as exc:
        print(redact_secrets(f"error: {exc}"), file=sys.stderr)
        return 2


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())