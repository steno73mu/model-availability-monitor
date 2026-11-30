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
from ..security.sanitizer import redact_secrets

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
    updated_at        TEXT NOT NULL,
    consecutive_failures INTEGER NOT NULL DEFAULT 0,
    cooldown_until TEXT,
    auth_blocked_until TEXT,
    missing_syncs INTEGER NOT NULL DEFAULT 0,
    execution_mode TEXT NOT NULL DEFAULT 'unknown',
    modality TEXT NOT NULL DEFAULT 'llm_chat',
    confidence TEXT NOT NULL DEFAULT 'UNKNOWN',
    access_status TEXT NOT NULL DEFAULT 'UNKNOWN',
    provider TEXT NOT NULL DEFAULT 'nvidia-build',
    source_type TEXT,
    source_uri TEXT,
    source_id TEXT
);
CREATE TABLE IF NOT EXISTS probe_events (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    model_id     TEXT NOT NULL,
    tier         INTEGER NOT NULL,
    status_code  INTEGER,
    latency_ms   REAL,
    ok           INTEGER NOT NULL,
    error        TEXT,
    created_at   TEXT NOT NULL,
    capability TEXT NOT NULL DEFAULT 'availability',
    idempotency_key TEXT,
    state TEXT
);
CREATE INDEX IF NOT EXISTS idx_probe_events_model ON probe_events (model_id);
CREATE TABLE IF NOT EXISTS sources (source_id TEXT PRIMARY KEY, source_type TEXT NOT NULL, source_uri TEXT, last_seen TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS capabilities (model_id TEXT NOT NULL, capability TEXT NOT NULL, status TEXT NOT NULL, evidence TEXT, verified_at TEXT, PRIMARY KEY(model_id, capability));
CREATE TABLE IF NOT EXISTS access_events (id INTEGER PRIMARY KEY, model_id TEXT NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL);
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

    def record_source(self, source_type: str, source_uri: str) -> str:
        """Upsert source provenance and return a stable source identifier."""
        import hashlib

        source_id = hashlib.sha256(f"{source_type}|{source_uri}".encode()).hexdigest()
        conn = self.connect()
        try:
            with conn:
                conn.execute(
                    "INSERT INTO sources(source_id, source_type, source_uri, last_seen) "
                    "VALUES (?, ?, ?, ?) ON CONFLICT(source_id) DO UPDATE SET "
                    "last_seen=excluded.last_seen",
                    (source_id, source_type, source_uri, _iso(_utcnow())),
                )
        finally:
            conn.close()
        return source_id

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
            conn.executescript(_SCHEMA)
            # Additive, idempotent migration for databases created by early
            # v1.2 previews. Never drop or rewrite existing evidence.
            model_columns = {row[1] for row in conn.execute("PRAGMA table_info(models)")}
            model_additions = {
                "consecutive_failures": "INTEGER NOT NULL DEFAULT 0",
                "cooldown_until": "TEXT",
                "auth_blocked_until": "TEXT",
                "missing_syncs": "INTEGER NOT NULL DEFAULT 0",
                "execution_mode": "TEXT NOT NULL DEFAULT 'unknown'",
                "modality": "TEXT NOT NULL DEFAULT 'llm_chat'",
                "confidence": "TEXT NOT NULL DEFAULT 'UNKNOWN'",
                "access_status": "TEXT NOT NULL DEFAULT 'UNKNOWN'",
                "provider": "TEXT NOT NULL DEFAULT 'nvidia-build'",
                "source_type": "TEXT",
                "source_uri": "TEXT",
                "source_id": "TEXT",
            }
            for name, definition in model_additions.items():
                if name not in model_columns:
                    conn.execute(f"ALTER TABLE models ADD COLUMN {name} {definition}")
            event_columns = {row[1] for row in conn.execute("PRAGMA table_info(probe_events)")}
            for name, definition in {
                "capability": "TEXT NOT NULL DEFAULT 'availability'",
                "idempotency_key": "TEXT",
                "state": "TEXT",
            }.items():
                if name not in event_columns:
                    conn.execute(f"ALTER TABLE probe_events ADD COLUMN {name} {definition}")
            conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_probe_events_idempotency ON probe_events(idempotency_key)")
            conn.execute("INSERT OR IGNORE INTO migrations(version,applied_at) VALUES(1,?)", (_iso(_utcnow()),))
            conn.execute("INSERT OR IGNORE INTO migrations(version,applied_at) VALUES(2,?)", (_iso(_utcnow()),))
            conn.commit()
        finally:
            conn.close()

    def probe_context(self, model_id: str) -> dict[str, object]:
        """Return persisted transition context and a rolling p95 latency baseline."""
        try:
            conn = self.connect(readonly=True)
        except sqlite3.OperationalError:
            return {}
        try:
            row = conn.execute(
                "SELECT state, consecutive_failures, cooldown_until, auth_blocked_until, execution_mode "
                "FROM models WHERE model_id = ?", (model_id,)
            ).fetchone()
            if row is None:
                return {}
            cutoff = _iso(_utcnow() - timedelta(days=14))
            latencies = [float(item[0]) for item in conn.execute(
                "SELECT latency_ms FROM probe_events WHERE model_id = ? AND ok = 1 "
                "AND latency_ms IS NOT NULL AND created_at >= ? ORDER BY latency_ms",
                (model_id, cutoff),
            ).fetchall()]
        finally:
            conn.close()
        p95 = latencies[min(len(latencies) - 1, int(0.95 * len(latencies)))] if latencies else None
        return {
            "state": row[0],
            "consecutive_failures": int(row[1] or 0),
            "cooldown_until": _parse(row[2]),
            "auth_blocked_until": _parse(row[3]),
            "execution_mode": row[4],
            "p95_latency_ms": p95,
        }

    # ----------------------------------------------------------------- writer
    def upsert_model(
        self,
        model_id: str,
        category: str | None,
        protocol: str | None,
        state: ModelState,
        detail: str | None = None,
        *,
        modality: str = "llm_chat",
        execution_mode: str = "unknown",
        provider: str = "nvidia-build",
        source_type: str | None = None,
        source_uri: str | None = None,
        source_id: str | None = None,
    ) -> None:
        """Insert a model, or refresh its metadata without touching its state."""
        conn = self.connect()
        try:
            with conn:
                conn.execute(
                    """
                    INSERT INTO models
                        (model_id, category, protocol, state, detail, updated_at, modality, execution_mode,
                         provider, source_type, source_uri, source_id)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(model_id) DO UPDATE SET
                        category   = excluded.category,
                        protocol   = excluded.protocol,
                        detail     = excluded.detail,
                        updated_at = excluded.updated_at,
                        modality = excluded.modality,
                        execution_mode = excluded.execution_mode,
                        provider = excluded.provider,
                        source_type = excluded.source_type,
                        source_uri = excluded.source_uri,
                        source_id = excluded.source_id
                    """,
                    (model_id, category, protocol, state.value, detail, _iso(_utcnow()), modality, execution_mode,
                     provider, source_type, source_uri, source_id),
                )
        finally:
            conn.close()

    def record_probe_events(
        self,
        events: list[ProbeEvent],
        states: dict[str, ModelState],
        scores: dict[str, float | None],
        *,
        failure_counts: dict[str, int] | None = None,
        cooldowns: dict[str, datetime | None] | None = None,
        auth_blocks: dict[str, datetime | None] | None = None,
        access_statuses: dict[str, str] | None = None,
        confidences: dict[str, str] | None = None,
    ) -> None:
        """Persist probe events and the derived state/score per model."""
        if not events:
            return
        conn = self.connect()
        try:
            with conn:
                now = _iso(_utcnow())
                for event in events:
                    inserted = conn.execute(
                        """
                        INSERT OR IGNORE INTO probe_events
                            (model_id, tier, status_code, latency_ms, ok, error, created_at, capability, idempotency_key, state)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            event.model_id,
                            event.tier,
                            event.status_code,
                            event.latency_ms,
                            int(event.ok),
                            redact_secrets(event.error),
                            _iso(event.created_at),
                            event.capability,
                            event.idempotency_key or __import__("hashlib").sha256(
                                f"{event.model_id}|{event.tier}|{event.capability}|{event.status_code}|{event.created_at.isoformat()}".encode()
                            ).hexdigest(),
                            event.state.value if event.state else None,
                        ),
                    )
                    if inserted.rowcount and event.status_code in (401, 403, 429):
                        conn.execute(
                            "INSERT INTO access_events(model_id, status, created_at) VALUES (?, ?, ?)",
                            (
                                event.model_id,
                                "THROTTLED" if event.status_code == 429 else "UNAUTHORIZED",
                                _iso(event.created_at),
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
                            updated_at      = excluded.updated_at,
                            consecutive_failures = COALESCE(?, models.consecutive_failures),
                            cooldown_until = COALESCE(?, models.cooldown_until),
                            auth_blocked_until = COALESCE(?, models.auth_blocked_until),
                            access_status = COALESCE(?, models.access_status),
                            confidence = COALESCE(?, models.confidence)
                        """,
                        (
                            model_id,
                            state.value,
                            scores.get(model_id),
                            now,
                            now,
                            (failure_counts or {}).get(model_id),
                            _iso((cooldowns or {})[model_id]) if model_id in (cooldowns or {}) and (cooldowns or {})[model_id] else None,
                            _iso((auth_blocks or {})[model_id]) if model_id in (auth_blocks or {}) and (auth_blocks or {})[model_id] else None,
                            (access_statuses or {}).get(model_id),
                            (confidences or {}).get(model_id),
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
                " last_probe_at, detail, modality, execution_mode, confidence, access_status "
                ", provider, source_type, source_uri, source_id FROM models ORDER BY model_id"
            ).fetchall()
            capability_rows = conn.execute(
                "SELECT model_id, capability, status FROM capabilities"
            ).fetchall()
            latency_rows = conn.execute(
                "SELECT model_id, latency_ms FROM probe_events "
                "WHERE ok = 1 AND latency_ms IS NOT NULL ORDER BY model_id, latency_ms"
            ).fetchall()
            access_counts = dict(conn.execute(
                "SELECT model_id, COUNT(*) FROM access_events GROUP BY model_id"
            ).fetchall())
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
                    modality=row[7] or "llm_chat",
                    execution_mode=row[8] or "unknown",
                    confidence=row[9] or "UNKNOWN",
                    access_status=row[10] or "UNKNOWN",
                    excluded_account_events=int(access_counts.get(row[0], 0)),
                    provider=row[11] or "nvidia-build",
                    source_type=row[12],
                    source_uri=row[13],
                    source_id=row[14],
                    capabilities={
                        item[1]: item[2]
                        for item in capability_rows
                        if item[0] == row[0]
                    },
                    p50_latency_ms=(
                        sorted(item[1] for item in latency_rows if item[0] == row[0])[
                            (sum(1 for item in latency_rows if item[0] == row[0]) - 1) // 2
                        ]
                        if any(item[0] == row[0] for item in latency_rows)
                        else None
                    ),
                )
            )
        return records[:limit]

    def get_model(self, model_id: str) -> ModelRecord | None:
        for record in self.query(limit=1_000_000):
            if record.model_id == model_id:
                return record
        return None

    def recent_probe_events(self, model_id: str, days: int = 14) -> list[ProbeEvent]:
        """Load technical evidence in the rolling reliability window."""
        cutoff = _iso(_utcnow() - timedelta(days=days))
        try:
            conn = self.connect(readonly=True)
        except sqlite3.OperationalError:
            return []
        try:
            rows = conn.execute(
                "SELECT tier, status_code, latency_ms, ok, error, capability, idempotency_key, created_at, state "
                "FROM probe_events WHERE model_id = ? AND created_at >= ? ORDER BY created_at",
                (model_id, cutoff),
            ).fetchall()
        finally:
            conn.close()
        return [
            ProbeEvent(
                model_id=model_id, tier=row[0], status_code=row[1],
                latency_ms=row[2], ok=bool(row[3]), error=row[4],
                capability=row[5], idempotency_key=row[6],
                created_at=_parse(row[7]) or _utcnow(),
                state=ModelState(row[8]) if row[8] else None,
            )
            for row in rows
        ]

    def reconcile_sync(self, present_model_ids: set[str]) -> dict[str, int]:
        """Retire models after three consecutive provider syncs omit them."""
        conn = self.connect()
        retired = reappeared = 0
        try:
            with conn:
                rows = conn.execute("SELECT model_id, state, missing_syncs FROM models").fetchall()
                for model_id, raw_state, missing_syncs in rows:
                    if model_id in present_model_ids:
                        if raw_state == ModelState.RETIRED.value:
                            reappeared += 1
                            next_state = ModelState.NOT_TESTED.value
                        else:
                            next_state = raw_state
                        conn.execute(
                            "UPDATE models SET missing_syncs = 0, state = ?, updated_at = ? WHERE model_id = ?",
                            (next_state, _iso(_utcnow()), model_id),
                        )
                    else:
                        count = int(missing_syncs or 0) + 1
                        next_state = ModelState.RETIRED.value if count >= 3 else raw_state
                        if count >= 3 and raw_state != ModelState.RETIRED.value:
                            retired += 1
                        conn.execute(
                            "UPDATE models SET missing_syncs = ?, state = ?, updated_at = ? WHERE model_id = ?",
                            (count, next_state, _iso(_utcnow()), model_id),
                        )
        finally:
            conn.close()
        return {"retired": retired, "reappeared": reappeared}

    def record_capability(
        self, model_id: str, capability: str, status: str, evidence: str | None = None
    ) -> None:
        """Persist capability evidence using the v1.2 evidence state vocabulary."""
        allowed = {"DECLARED", "DOCUMENTED", "VERIFIED", "DECLARED_UNSUPPORTED", "VERIFIED_UNSUPPORTED", "UNKNOWN"}
        if status not in allowed:
            raise ValueError(f"invalid capability evidence status: {status}")
        conn = self.connect()
        try:
            with conn:
                conn.execute(
                    "INSERT INTO capabilities(model_id, capability, status, evidence, verified_at) "
                    "VALUES (?, ?, ?, ?, ?) ON CONFLICT(model_id, capability) DO UPDATE SET "
                    "status=excluded.status, evidence=excluded.evidence, verified_at=excluded.verified_at",
                    (model_id, capability, status, redact_secrets(evidence), _iso(_utcnow()) if status.startswith("VERIFIED") else None),
                )
        finally:
            conn.close()

    def history(self, model_id: str, limit: int = 20) -> list[dict[str, object]]:
        """Return sanitized probe history for inspect; this is read-only."""
        try:
            conn = self.connect(readonly=True)
        except sqlite3.OperationalError:
            return []
        try:
            rows = conn.execute(
                "SELECT tier, capability, status_code, latency_ms, ok, error, created_at, state "
                "FROM probe_events WHERE model_id = ? ORDER BY created_at DESC, id DESC LIMIT ?",
                (model_id, max(0, limit)),
            ).fetchall()
        finally:
            conn.close()
        return [
            {
                "tier": row[0], "capability": row[1], "status_code": row[2],
                "latency_ms": row[3], "ok": bool(row[4]),
                "error": redact_secrets(row[5]), "created_at": row[6], "state": row[7],
            }
            for row in rows
        ]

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