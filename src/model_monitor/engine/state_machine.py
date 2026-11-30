"""Map one probe outcome to a model state."""
from ..domain.enums import ModelState
from ..domain.schemas import ProbeEvent
LATENCY_DEGRADED_MS=15000.0
def classify(event:ProbeEvent)->ModelState:
 if event.status_code is None:
  return ModelState.UNSUPPORTED_TEST if event.error and "unsupported" in event.error.lower() else ModelState.UNAVAILABLE
 if 200<=event.status_code<300:
  if not event.ok:return ModelState.UNAVAILABLE
  return ModelState.DEGRADED if (event.latency_ms or 0)>LATENCY_DEGRADED_MS else ModelState.AVAILABLE
 if event.status_code in (401,403):return ModelState.AUTH_REQUIRED
 if event.status_code==429:return ModelState.RATE_LIMITED
 if event.status_code in (404,410):return ModelState.NOT_DEPLOYED
 if event.status_code==400:return ModelState.UNSUPPORTED_TEST
 return ModelState.UNAVAILABLE
