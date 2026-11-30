from model_monitor.domain.enums import ModelState
from model_monitor.domain.schemas import ProbeEvent
from model_monitor.engine.state_machine import classify
def test_valid_201_is_available():
 assert classify(ProbeEvent(model_id="m",tier=1,status_code=201,latency_ms=100,ok=True)) is ModelState.AVAILABLE
def test_invalid_2xx_is_not_available():
 assert classify(ProbeEvent(model_id="m",tier=1,status_code=204,latency_ms=100,ok=False)) is ModelState.UNAVAILABLE

def test_http_410_marks_model_retired():
 assert classify(ProbeEvent(model_id="m", tier=1, status_code=410, ok=False)) is ModelState.RETIRED


def test_http_404_marks_hosted_model_unavailable():
 assert classify(ProbeEvent(model_id="m", tier=1, status_code=404, ok=False), execution_mode="hosted_serverless") is ModelState.UNAVAILABLE


def test_http_404_marks_downloadable_nim_not_deployed():
 assert classify(ProbeEvent(model_id="m", tier=1, status_code=404, ok=False), execution_mode="nim_container_downloadable") is ModelState.NOT_DEPLOYED

def test_http_status_takes_precedence_over_provider_error_wording():
 assert classify(ProbeEvent(model_id="m", tier=1, status_code=410, ok=False, error="unsupported because model retired")) is ModelState.RETIRED
 assert classify(ProbeEvent(model_id="m", tier=1, status_code=404, ok=False, error="unsupported model or endpoint")) is ModelState.UNAVAILABLE
