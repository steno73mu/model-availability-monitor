from datetime import datetime,timezone,timedelta
from model_monitor.domain.schemas import ProbeEvent
from model_monitor.engine.reliability import weighted_score
from model_monitor.engine.state_machine import classify
from model_monitor.domain.enums import ModelState

def test_429_excluded_and_low_sample_confidence():
 events=[ProbeEvent(model_id="x",tier=1,status_code=429,ok=False),ProbeEvent(model_id="x",tier=1,status_code=200,ok=True,latency_ms=1)]
 score,n,confidence=weighted_score(events)
 assert n==1 and score is None and confidence=="INSUFFICIENT_DATA"

def test_reliability_requires_three_events():
 events=[ProbeEvent(model_id="x",tier=1,status_code=200,ok=True,latency_ms=10) for _ in range(3)]
 score,n,confidence=weighted_score(events)
 assert n==3 and score is not None and confidence=="LOW"

def test_state_transition_transient_error_degrades_existing_model():
 event=ProbeEvent(model_id="x",tier=1,status_code=503,ok=False)
 assert classify(event,previous=ModelState.AVAILABLE)==ModelState.DEGRADED

def test_http_410_not_deployed():
 assert classify(ProbeEvent(model_id="x",tier=1,status_code=410,ok=False))==ModelState.NOT_DEPLOYED
