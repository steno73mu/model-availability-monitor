"""State transitions including consecutive failures and retirement."""
from datetime import datetime,timezone
from ..domain.enums import ModelState
from ..domain.schemas import ProbeEvent
LATENCY_DEGRADED_MS=15000.0

def classify(event:ProbeEvent, *, previous:ModelState|None=None, consecutive_failures:int=0, baseline_p95_ms:float|None=None)->ModelState:
 if event.status_code is None:return ModelState.UNSUPPORTED_TEST if event.error and "unsupported" in event.error.lower() else (ModelState.DEGRADED if previous in (ModelState.AVAILABLE,ModelState.DEGRADED) else ModelState.UNAVAILABLE)
 if 200<=event.status_code<300:
  if not event.ok:return ModelState.UNAVAILABLE
  threshold=max(LATENCY_DEGRADED_MS,3*baseline_p95_ms) if baseline_p95_ms else LATENCY_DEGRADED_MS
  return ModelState.DEGRADED if (event.latency_ms or 0)>threshold else ModelState.AVAILABLE
 if event.status_code in (401,403):return ModelState.AUTH_REQUIRED
 if event.status_code==429:return ModelState.RATE_LIMITED
 if event.status_code in (404,410):return ModelState.NOT_DEPLOYED
 if event.status_code==400:return ModelState.UNSUPPORTED_TEST
 return ModelState.UNAVAILABLE if consecutive_failures>=1 else ModelState.DEGRADED
