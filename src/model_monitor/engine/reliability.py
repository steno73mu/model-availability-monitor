"""Technical reliability score with time decay, exclusions, and confidence."""
from datetime import datetime,timezone,timedelta
from math import exp,log
from ..domain.schemas import ProbeEvent
EXCLUDED_STATUS_CODES=frozenset({429,401,403})
WINDOW_DAYS=14;HALF_LIFE_DAYS=5

def _score(e):
 if e.status_code in EXCLUDED_STATUS_CODES:return None
 if e.ok and e.status_code is not None and 200<=e.status_code<300:return 1.0
 if e.status_code is None:return 0.0
 return 0.0

def weighted_score(events,now=None):
 now=now or datetime.now(timezone.utc); numerator=denominator=0.0;count=0;days=set()
 for e in events:
  v=_score(e)
  if v is None:continue
  at=getattr(e,"created_at",None) or now
  age=max(0,(now-at).total_seconds()/86400)
  if age>WINDOW_DAYS:continue
  w=exp(-log(2)*age/HALF_LIFE_DAYS);numerator+=v*w;denominator+=w;count+=1;days.add(at.date())
 if not count:return None,0,"INSUFFICIENT_DATA"
 raw=numerator/denominator;confidence="INSUFFICIENT_DATA" if count<3 else ("LOW" if count<10 else ("MEDIUM" if count<25 or len(days)<3 else "HIGH"))
 if count<3:return None,count,confidence
 if count<10:raw=(count*raw+(10-count)*.5)/10
 return round(raw,4),count,confidence

def technical_score(events):
 score,_,_=weighted_score(events);return score
