"""Read-only-by-default HTTP API for Hermes and other clients."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field

from .connectors.nvidia import NVIDIAConnector, classify_protocol
from .domain.schemas import DiscoveredModel
from .engine.prober import Prober
from .storage.sqlite_store import SQLiteStore

DEFAULT_DB = os.environ.get("MODEL_MONITOR_DB", "monitor.db")


class ProbeRequest(BaseModel):
    model_id: str = Field(min_length=1, max_length=256)
    online: bool = False
    force: bool = False
    budget_seconds: float = Field(default=10.0, gt=0, le=60)
    capability: Literal["availability"] = "availability"


def create_app(*, store: SQLiteStore | None = None) -> FastAPI:
    """Build an API app and initialize its registry when the server starts."""
    registry = store or SQLiteStore(Path(DEFAULT_DB))

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        # The API must be usable on first launch, before the first CLI sync.
        # Schema creation is additive/idempotent and leaves existing evidence intact.
        registry.init_schema()
        yield

    app = FastAPI(
        title="Model Availability Monitor API",
        version="1.2.1",
        description=(
            "Hermes-facing API for model availability and capability evidence. "
            "Reads are local and read-only; remote probes require online=true."
        ),
        lifespan=lifespan,
    )
    app.state.store = registry

    @app.get("/health", tags=["system"])
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "model-availability-monitor"}

    @app.get("/models", tags=["models"])
    def list_models(
        state: str | None = Query(default=None),
        limit: int = Query(default=100, ge=1, le=1000),
    ) -> dict[str, object]:
        from .domain.enums import ModelState

        try:
            selected_state = ModelState(state) if state else None
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="invalid model state") from exc
        records = registry.query(state=selected_state, limit=limit)
        return {
            "count": len(records),
            "models": [record.model_dump(mode="json") for record in records],
        }

    # Provider identifiers commonly contain slashes (for example
    # "meta/llama-3.1-8b-instruct"). Register the history route first so the
    # path converter cannot consume its trailing "/history" segment.
    @app.get("/models/{model_id:path}/history", tags=["models"])
    def model_history(
        model_id: str, limit: int = Query(default=20, ge=0, le=500)
    ) -> dict[str, object]:
        if registry.get_model(model_id) is None:
            raise HTTPException(status_code=404, detail="model not found")
        return {"model_id": model_id, "events": registry.history(model_id, limit)}

    @app.get("/models/{model_id:path}", tags=["models"])
    def get_model(model_id: str) -> dict[str, object]:
        record = registry.get_model(model_id)
        if record is None:
            raise HTTPException(status_code=404, detail="model not found")
        return record.model_dump(mode="json")

    @app.post("/probe", tags=["probes"])
    def probe_model(request: ProbeRequest) -> dict[str, object]:
        if not request.online:
            raise HTTPException(
                status_code=403,
                detail="remote probing disabled; set online=true explicitly",
            )
        record = registry.get_model(request.model_id)
        if record is None:
            raise HTTPException(status_code=404, detail="model not found in registry")
        modality = record.modality or record.category or "llm_chat"
        target = DiscoveredModel(
            model_id=record.model_id,
            category=record.category or modality,
            modality=modality,
            protocol=classify_protocol(modality),
            execution_mode=record.execution_mode,
        )
        try:
            events = Prober(
                NVIDIAConnector(),
                registry,
                budget_seconds=request.budget_seconds,
            ).run(
                [target],
                online=True,
                force=request.force,
                tier=1,
                capability=request.capability,
            )
        except Exception as exc:
            # Never echo provider exception text: it can contain request details.
            raise HTTPException(status_code=502, detail="provider probe failed") from exc
        return {
            "model_id": request.model_id,
            "probe_events": [event.model_dump(mode="json") for event in events],
        }

    return app


def run() -> None:
    """Run the API server using Uvicorn."""
    import uvicorn

    uvicorn.run("model_monitor.api:app", host="127.0.0.1", port=8765)


app = create_app()
