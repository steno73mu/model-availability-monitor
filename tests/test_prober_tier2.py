import httpx
from model_monitor.connectors.nvidia import NVIDIAConnector
from model_monitor.domain.schemas import DiscoveredModel
from model_monitor.engine.prober import Prober
def test_tier2_is_disabled_by_default():
 paths=[]
 def handler(req):
  paths.append(req.url.path);return httpx.Response(200,json={"choices":[{"message":{"content":"ok"}}]})
 connector=NVIDIAConnector(transport=httpx.MockTransport(handler))
 events=Prober(connector,budget_seconds=10).run([DiscoveredModel(model_id="meta/llama-3.1-8b-instruct",category="chat")],online=True)
 assert len(events)==1 and events[0].tier==1 and paths==["/v1/chat/completions"]
