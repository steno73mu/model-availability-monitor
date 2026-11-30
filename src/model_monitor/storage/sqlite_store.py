"""SQLite persistence (WAL) for the monitor.

Write path (``sync``/``probe``) opens the database read/write; the read path
(``query``/``recommend``) opens it **read-only** via a ``file:...?mode=ro`` URI
so it can never mutate evidence.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

from ..domain.enums import EvidenceStatus, ModelState
from ..domain.schemas import ModelRecord, ProbeEvent

DEFAULT_FRESH_WINDOW_SECONDS = 86_400

_SCHEMA = """
CREATE TABLE IF NOT EXISTS models (
    model_id          TEXT PRIMARY KEY,
    category          TEXT,
    protocol          TEXT,
    state             TEXT NOT NULL,
    technical_score   REAL,
    last_probe_at     TEXT,
    detail            TEXT,
    updated_at        TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS probe_events (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    model_id     TEXT NOT NULL,
    tier         INTEGER NOT NULL,
    status_code  INTEGER,
    latency_ms   REAL,
    ok           INTEGER NOT NULL,
    error        TEXT,
    created_at   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_probe_events_model ON probe_events (model_id);\nCREATE TABLE IF NOT EXISTS sources (source_id TEXT PRIMARY KEY, source_type TEXT NOT NULL, source_uri TEXT, last_seen TEXT NOT NULL);\nCREATE TABLE IF NOT EXISTS capabilities (model_id TEXT NOT NULL, capability TEXT NOT NULL, status TEXT NOT NULL, evidence TEXT, verified_at TEXT, PRIMARY KEY(model_id, capability));\nCREATE TABLE IF NOT EXISTS access_events (id INTEGER PRIMARY KEY, model_id TEXT NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL);\nCREATE TABLE IF NOT EXISTS migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL);
"""


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _iso(moment: datetime) -> str:
    return moment.isoformat()


def _parse(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _evidence_status(
    last_probe_at: datetime | None, state: ModelState, window: timedelta
) -> EvidenceStatus:
    if last_probe_at is None or state == ModelState.NOT_TESTED:
        return EvidenceStatus.STALE_OR_EMPTY
    age = _utcnow() - last_probe_at
    if timedelta(0) <= age <= window:
        return EvidenceStatus.FRESH
    return EvidenceStatus.STALE_OR_EMPTY


class SQLiteStore:
    """Persistence for models, probe events and derived state."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    # ------------------------------------------------------------------ conns
    def connect(self, readonly: bool = False) -> sqlite3.Connection:
        """Open the database.

        ``readonly=True`` uses a ``mode=ro`` URI: any write attempt fails with
        ``sqlite3.OperationalError``. Opening a nonexistent file read-only also
        raises, which callers treat as "no evidence".
        """
        if readonly:
            uri = f"file:{quote(str(self.path.resolve()))}?mode=ro"
            conn = sqlite3.connect(uri, uri=True)
        else:
            if self.path.parent and not self.path.parent.exists():
                self.path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(self.path)
            conn.execute("PRAGMA journal_mode=WAL")
        return conn

    def init_schema(self) -> None:
        conn = self.connect()
        try:
            conn.executescript(_SCHEMA)\n            conn.execute("INSERT OR IGNORE INTO migrations(version,applied_at) VALUES(1,?)",( _iso(_utcnow()),))
            conn.commit()
        finally:
            conn.close()

    # ----------------------------------------------------------------- writer
    def upsert_model(
        self,
        model_id: str,
        category: str | None,
        protocol: str | None,
        state: ModelState,
        detail: str | None = None,
    ) -> None:
        """Insert a model, or refresh its metadata without touching its state."""
        conn = self.connect()
        try:
            with conn:
                conn.execute(
                    """
                    INSERT INTO models
                        (model_id, category, protocol, state, detail, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(model_id) DO UPDATE SET
                        category   = excluded.category,
                        protocol   = excluded.protocol,
                        detail     = excluded.detail,
                        updated_at = excluded.updated_at
                    """,
                    (model_id, category, protocol, state.value, detail, _iso(_utcnow())),
                )
        finally:
            conn.close()

    def record_probe_events(
        self,
        events: list[ProbeEvent],
        states: dict[str, ModelState],
        scores: dict[str, float | None],
    ) -> None:
        """Persist probe events and the derived state/score per model."""
        if not events:
            return
        conn = self.connect()
        try:
            with conn:
                now = _iso(_utcnow())
                for event in events:
                    conn.execute(
                        """
                        INSERT INTO probe_events
                            (model_id, tier, status_code, latency_ms, ok, error, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            event.model_id,
                            event.tier,
                            event.status_code,
                            event.latency_ms,
                            int(event.ok),
                            event.error,
                            now,
                        ),
                    )
                for model_id, state in states.items():
                    conn.execute(
                        """
                        INSERT INTO models
                            (model_id, state, technical_score, last_probe_at, updated_at)
                        VALUES (?, ?, ?, ?, ?)
                        ON CONFLICT(model_id) DO UPDATE SET
                            state           = excluded.state,
                            technical_score = excluded.technical_score,
                            last_probe_at   = excluded.last_probe_at,
                            updated_at      = excluded.updated_at
                        """,
                        (
                            model_id,
                            state.value,
                            scores.get(model_id),
                            now,
                            now,
                        ),
                    )
        finally:
            conn.close()

    # ----------------------------------------------------------------- reader
    def query(
        self,
        *,
        state: ModelState | None = None,
        limit: int = 100,
        fresh_within_seconds: int = DEFAULT_FRESH_WINDOW_SECONDS,
    ) -> list[ModelRecord]:
        """Read model rows. Opens the database read-only; never writes."""
        try:
            conn = self.connect(readonly=True)
        except sqlite3.OperationalError:
            return []  # database missing or unreadable -> no evidence
        try:
            rows = conn.execute(
                "SELECT model_id, category, protocol, state, technical_score,"
                " last_probe_at, detail FROM models ORDER BY model_id"
            ).fetchall()
        finally:
            conn.close()

        window = timedelta(seconds=fresh_within_seconds)
        records: list[ModelRecord] = []
        for row in rows:
            record_state = ModelState(row[3])
            if state is not None and record_state is not state:
                continue
            last_probe_at = _parse(row[5])
            records.append(
                ModelRecord(
                    model_id=row[0],
                    category=row[1],
                    protocol=row[2],
                    state=record_state,
                    technical_score=row[4],
                    last_probe_at=last_probe_at,
                    evidence_status=_evidence_status(last_probe_at, record_state, window),
                    detail=row[6],
                )
            )
        return records[:limit]

    def get_model(self, model_id: str) -> ModelRecord | None:
        for record in self.query(limit=1_000_000):
            if record.model_id == model_id:
                return record
        return None

    def last_probe_at(self, model_id: str) -> datetime | None:
        """Read the last probe timestamp for deduplication (read-only)."""
        try:
            conn = self.connect(readonly=True)
        except sqlite3.OperationalError:
            return None
        try:
            row = conn.execute(
                "SELECT last_probe_at FROM models WHERE model_id = ?", (model_id,)
            ).fetchone()
        finally:
            conn.close()
        return _parse(row[0]) if row else None