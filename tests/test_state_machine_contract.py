from model_monitor.domain.enums import ModelState
from model_monitor.domain.schemas import ProbeEvent
from model_monitor.engine.state_machine import classify
def test_valid_201_is_available():
 assert classify(ProbeEvent(model_id="m",tier=1,status_code=201,latency_ms=100,ok=True)) is ModelState.AVAILABLE
def test_invalid_2xx_is_not_available():
 assert classify(ProbeEvent(model_id="m",tier=1,status_code=204,latency_ms=100,ok=False)) is ModelState.UNAVAILABLE
