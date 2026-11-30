"""Budgeted Tier 1 probing; Tier 2 requires explicit opt-in."""
from __future__ import annotations
import time
from ..connectors.nvidia import classify_category
from ..domain.enums import ModelState
from ..domain.schemas import DiscoveredModel,ProbeEvent
from .reliability import technical_score
from .state_machine import classify
class Prober:
 def __init__(self,connector,store=None,*,budget_seconds=60.0,fresh_within_seconds=21600,tier2_enabled=False):
  if budget_seconds<0 or fresh_within_seconds<0:raise ValueError("budgets must be non-negative")
  self.connector,self.store=connector,store;self.budget_seconds,self.fresh_within_seconds=budget_seconds,fresh_within_seconds;self.tier2_enabled=tier2_enabled
 def _recently_probed(self,model_id):
  if self.store is None:return False
  last=self.store.last_probe_at(model_id)
  if last is None:return False
  from datetime import datetime,timezone
  age=(datetime.now(timezone.utc)-last).total_seconds()
  return 0<=age<=self.fresh_within_seconds
 def run(self,models:list[DiscoveredModel],*,online:bool)->list[ProbeEvent]:
  start=time.monotonic();seen=set();events=[]
  for model in models:
   if time.monotonic()-start>=self.budget_seconds:break
   if model.model_id in seen or self._recently_probed(model.model_id):continue
   seen.add(model.model_id);category=model.category or classify_category(model.model_id)
   event=self.connector.probe(model.model_id,category=category,online=online,tier=1);events.append(event)
   if self.tier2_enabled and event.ok and 200<=(event.status_code or 0)<300 and time.monotonic()-start<self.budget_seconds:
    events.append(self.connector.probe(model.model_id,category=category,online=online,tier=2))
  if self.store is not None:self._persist(events)
  return events
 def _persist(self,events):
  grouped={}
  for e in events:grouped.setdefault(e.model_id,[]).append(e)
  states,scores={},{}
  for mid,items in grouped.items():
   deepest=max(items,key=lambda x:x.tier);states[mid]=classify(deepest);scores[mid]=technical_score(items)
  self.store.record_probe_events(events,states,scores)
