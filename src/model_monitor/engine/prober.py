"""Budgeted Tier 1 probing with TTL, deduplication, and retry suppression."""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

from ..connectors.nvidia import classify_category
from ..domain.enums import ModelState
from ..domain.schemas import DiscoveredModel, ProbeEvent
from .reliability import weighted_score
from .state_machine import classify


class Prober:
    def __init__(
        self,
        connector,
        store=None,
        *,
        budget_seconds: float = 60.0,
        fresh_within_seconds: int = 21_600,
        tier2_enabled: bool = False,
    ):
        if budget_seconds < 0 or fresh_within_seconds < 0:
            raise ValueError("budgets must be non-negative")
        self.connector = connector
        self.store = store
        self.budget_seconds = budget_seconds
        self.fresh_within_seconds = fresh_within_seconds
        self.tier2_enabled = tier2_enabled

    def _recently_probed(self, model_id: str) -> bool:
        if self.store is None:
            return False
        last = self.store.last_probe_at(model_id)
        if last is None:
            return False
        age = (datetime.now(timezone.utc) - last).total_seconds()
        return 0 <= age <= self.fresh_within_seconds

    def _retry_blocked(self, model_id: str) -> bool:
        if self.store is None:
            return False
        context = self.store.probe_context(model_id)
        now = datetime.now(timezone.utc)
        cooldown = context.get("cooldown_until")
        auth_block = context.get("auth_blocked_until")
        return bool(
            (isinstance(cooldown, datetime) and cooldown > now)
            or (isinstance(auth_block, datetime) and auth_block > now)
        )

    def run(
        self,
        models: list[DiscoveredModel],
        *,
        online: bool,
        force: bool = False,
        tier: int = 1,
        capability: str = "availability",
    ) -> list[ProbeEvent]:
        start = time.monotonic()
        seen: set[str] = set()
        events: list[ProbeEvent] = []
        for model in models:
            if time.monotonic() - start >= self.budget_seconds:
                break
            if model.model_id in seen or self._retry_blocked(model.model_id):
                continue
            if not force and self._recently_probed(model.model_id):
                continue
            seen.add(model.model_id)
            category = model.category or classify_category(model.model_id)
            event = self.connector.probe(
                model.model_id, category=category, online=online, tier=tier,
                capability=capability,
            )
            event.capability = capability
            events.append(event)
            if (
                self.tier2_enabled and tier == 1 and event.ok
                and 200 <= (event.status_code or 0) < 300
                and time.monotonic() - start < self.budget_seconds
            ):
                deeper = self.connector.probe(
                    model.model_id, category=category, online=online, tier=2,
                    capability=capability,
                )
                deeper.capability = capability
                events.append(deeper)
        if self.store is not None:
            self._persist(events)
        return events

    def _persist(self, events: list[ProbeEvent]) -> None:
        grouped: dict[str, list[ProbeEvent]] = {}
        for event in events:
            grouped.setdefault(event.model_id, []).append(event)

        states: dict[str, ModelState] = {}
        scores: dict[str, float | None] = {}
        failure_counts: dict[str, int] = {}
        cooldowns: dict[str, datetime | None] = {}
        auth_blocks: dict[str, datetime | None] = {}
        access_statuses: dict[str, str] = {}
        confidences: dict[str, str] = {}
        now = datetime.now(timezone.utc)

        for model_id, items in grouped.items():
            context = self.store.probe_context(model_id)
            previous = ModelState(context["state"]) if context.get("state") else None
            failures = int(context.get("consecutive_failures", 0))
            baseline = context.get("p95_latency_ms")
            final_state = previous or ModelState.NOT_TESTED
            for event in sorted(items, key=lambda item: item.tier):
                final_state = classify(
                    event,
                    previous=final_state,
                    consecutive_failures=failures,
                    baseline_p95_ms=baseline if isinstance(baseline, (int, float)) else None,
                    execution_mode=context.get("execution_mode", "unknown"),
                )
                event.state = final_state
                if event.status_code in (401, 403):
                    access_statuses[model_id] = "UNAUTHORIZED"
                    auth_blocks[model_id] = now + timedelta(hours=24)
                elif event.status_code == 429:
                    access_statuses[model_id] = "THROTTLED"
                    delay = event.retry_after_seconds or 900
                    cooldowns[model_id] = now + timedelta(seconds=delay)
                elif event.ok and event.status_code is not None and 200 <= event.status_code < 300:
                    access_statuses[model_id] = "OK"
                    failures = 0
                    cooldowns[model_id] = now
                    auth_blocks[model_id] = now
                elif (
                    event.status_code is None
                    or event.status_code >= 500
                    or (200 <= event.status_code < 300 and not event.ok)
                ):
                    failures += 1
            states[model_id] = final_state
            failure_counts[model_id] = failures
            historical = self.store.recent_probe_events(model_id)
            score, _, confidence = weighted_score(historical + items)
            scores[model_id] = score
            confidences[model_id] = confidence

        self.store.record_probe_events(
            events,
            states,
            scores,
            failure_counts=failure_counts,
            cooldowns=cooldowns,
            auth_blocks=auth_blocks,
            access_statuses=access_statuses,
            confidences=confidences,
        )
        for event in events:
            if event.capability == "availability":
                continue
            if event.ok and event.status_code is not None and 200 <= event.status_code < 300:
                status = "VERIFIED"
            elif event.error and "unsupported" in event.error.lower():
                status = "VERIFIED_UNSUPPORTED"
            else:
                status = "UNKNOWN"
            self.store.record_capability(
                event.model_id, event.capability, status, event.error
            )
