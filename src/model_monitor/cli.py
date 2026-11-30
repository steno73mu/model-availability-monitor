"""Offline-first CLI."""
from __future__ import annotations
import argparse,json,os,sys,sqlite3\nfrom contextlib import contextmanager\nimport socket
from pathlib import Path
from .connectors.nvidia import NVIDIAConnector,classify_category,classify_protocol
from .domain.enums import ModelState
from .domain.schemas import SCHEMA_VERSION,DiscoveredModel
from .engine.prober import Prober
from .engine.recommender import Recommender
from .security.sanitizer import OnlineAuthorizationError,redact_secrets
from .storage.sqlite_store import DEFAULT_FRESH_WINDOW_SECONDS,SQLiteStore
DEFAULT_DB=os.environ.get("MODEL_MONITOR_DB","monitor.db")
EXIT_OK,EXIT_INVALID_ARGUMENT,EXIT_NETWORK_AUTHORIZATION_REQUIRED,EXIT_REGISTRY_NOT_INITIALIZED=0,2,3,4\nclass NetworkDisabledError(RuntimeError): pass\n@contextmanager\ndef offline_guard():\n original_socket,original_create=socket.socket,socket.create_connection\n def denied(*args,**kwargs): raise NetworkDisabledError("network disabled in consultive command")\n socket.socket=denied;socket.create_connection=denied\n try: yield\n finally: socket.socket,socket.create_connection=original_socket,original_create
def build_parser():
 p=argparse.ArgumentParser(prog="model-monitor",description="Offline-first model monitor")
 p.add_argument("--db",default=DEFAULT_DB)
 sub=p.add_subparsers(dest="command",required=True)
 s=sub.add_parser("sync");s.add_argument("--online",action="store_true");s.add_argument("--json",action="store_true")
 b=sub.add_parser("probe");b.add_argument("--online",action="store_true");b.add_argument("--budget-seconds",type=float,default=60.0);b.add_argument("--json",action="store_true")
 q=sub.add_parser("query");q.add_argument("--state","--status",dest="state",choices=[x.value for x in ModelState]);q.add_argument("--limit",type=int,default=50);q.add_argument("--json",action="store_true")
 i=sub.add_parser("inspect");i.add_argument("model_id");i.add_argument("--json",action="store_true")
 r=sub.add_parser("recommend");r.add_argument("--limit",type=int,default=10);r.add_argument("--fresh-within-seconds",type=int,default=DEFAULT_FRESH_WINDOW_SECONDS);r.add_argument("--json",action="store_true")
 return p
def _print(payload): print(redact_secrets(json.dumps(payload,indent=2,default=str)))
def _cmd_sync(a,store):
 models=NVIDIAConnector().discover(online=a.online)
 for m in models:
  state=ModelState.NOT_TESTED if m.source=="endpoint" else ModelState.NOT_LISTED
  store.upsert_model(m.model_id,m.category or classify_category(m.model_id),m.protocol or classify_protocol(m.category),state)
 _print({"command":"sync","discovered":len(models),"schema_version":SCHEMA_VERSION});return 0
def _cmd_probe(a,store):
 connector=NVIDIAConnector();prober=Prober(connector,store,budget_seconds=a.budget_seconds)
 candidates=(ModelState.NOT_TESTED,ModelState.NOT_DEPLOYED,ModelState.UNSUPPORTED_TEST,ModelState.AVAILABLE,ModelState.DEGRADED,ModelState.RATE_LIMITED,ModelState.UNAVAILABLE)
 targets=[DiscoveredModel(model_id=x.model_id,category=x.category) for x in store.query(limit=100000) if x.state in candidates]
 events=prober.run(targets,online=a.online)
 _print({"command":"probe","probe_events":len(events),"models":sorted({x.model_id for x in events})});return 0
def _cmd_query(a,store):
 records=store.query(state=ModelState(a.state) if a.state else None,limit=a.limit)
 _print({"command":"query","count":len(records),"records":[x.model_dump(mode="json") for x in records]});return 0
def _cmd_inspect(a,store):
 record=store.get_model(a.model_id)
 if record is None:_print({"command":"inspect","model_id":a.model_id,"found":False});return 2
 _print({"command":"inspect","found":True,"record":record.model_dump(mode="json")});return 0
def _cmd_recommend(a,store):
 report=Recommender(store,fresh_within_seconds=a.fresh_within_seconds,limit=a.limit).recommend()
 _print({"command":"recommend","report":report.model_dump(mode="json")});return 0
_HANDLERS={"sync":_cmd_sync,"probe":_cmd_probe,"query":_cmd_query,"inspect":_cmd_inspect,"recommend":_cmd_recommend}
def main(argv=None):
 a=build_parser().parse_args(argv)
 if a.command in ("sync","probe") and not a.online:
  print("error: remote access denied; pass --online",file=sys.stderr);return 3
 store=SQLiteStore(a.db)
 try:
  if a.command in ("sync","probe"):store.init_schema()
  else:
   try:
    initialized = Path(a.db).is_file() and bool(store.query(limit=1))
   except sqlite3.Error:
    initialized = False
   if not initialized:
    print("error: registry missing or empty; run sync --online first",file=sys.stderr);return 4
  if a.command in ("query","inspect","recommend"):\n   with offline_guard(): return _HANDLERS[a.command](a,store)\n  return _HANDLERS[a.command](a,store)
 except OnlineAuthorizationError as e:
  print(redact_secrets(f"error: {e}"),file=sys.stderr);return 3
if __name__=="__main__":raise SystemExit(main())
