"""Prober: budget-limited, deduplicated Tier 1/Tier 2 probing."""

from __future__ import annotations

import time

from ..connectors.nvidia import classify_category
from ..domain.enums import ModelState
from ..domain.schemas import DiscoveredModel, ProbeEvent
from .reliability import technical_score
from .state_machine import classify


class Prober:
    """Probe models within a time budget, skipping recently-probed ones."""

    def __init__(
        self,
        connector,
        store=None,
        *,
        budget_seconds: float = 60.0,
        fresh_within_seconds: int = 86_400,
        tier2_enabled: bool = True,
    ) -> None:
        self.connector = connector
        self.store = store
        self.budget_seconds = budget_seconds
        self.fresh_within_seconds = fresh_within_seconds
        self.tier2_enabled = tier2_enabled

    # ----------------------------------------------------------- deduplication
    def _recently_probed(self, model_id: str) -> bool:
        if self.store is None:
            return False
        last = self.store.last_probe_at(model_id)
        if last is None:
            return False
        from datetime import datetime, timezone

        age = (datetime.now(timezone.utc) - last).total_seconds()
        return 0 <= age <= self.fresh_within_seconds

    # -------------------------------------------------------------------- run
    def run(self, models: list[DiscoveredModel], *, online: bool) -> list[ProbeEvent]:
        start = time.monotonic()
        seen: set[str] = set()
        events: list[ProbeEvent] = []

        for model in models:
            if time.monotonic() - start >= self.budget_seconds:
                break  # budget exhausted: stop probing, keep what we have
            if model.model_id in seen:
                continue  # in-run deduplication
            if self._recently_probed(model.model_id):
                continue  # evidence still fresh: deduplication across runs
            seen.add(model.model_id)

            category = model.category or classify_category(model.model_id)
            event = self.connector.probe(
                model.model_id, category=category, online=online, tier=1
            )
            events.append(event)

            if (
                self.tier2_enabled
                and event.ok
                and event.status_code == 200
                and time.monotonic() - start < self.budget_seconds
            ):
                events.append(
                    self.connector.probe(
                        model.model_id, category=category, online=online, tier=2
                    )
                )

        if self.store is not None:
            self._persist(events)
        return events

    # -------------------------------------------------------------- persistence
    def _persist(self, events: list[ProbeEvent]) -> None:
        by_model: dict[str, list[ProbeEvent]] = {}
        for event in events:
            by_model.setdefault(event.model_id, []).append(event)

        states: dict[str, ModelState] = {}
        scores: dict[str, float | None] = {}
        for model_id, model_events in by_model.items():
            deepest = max(model_events, key=lambda e: e.tier)
            states[model_id] = classify(deepest)
            scores[model_id] = technical_score(model_events)
        self.store.record_probe_events(events, states, scores)