"""Authorization guard and secret sanitizer."""
import re
from typing import Any
class OnlineAuthorizationError(RuntimeError):pass
def require_online_authorization(online:bool)->None:
 if not online:raise OnlineAuthorizationError("remote access denied: pass --online to authorize network calls")
_PATTERNS=((re.compile(r"nvapi-[A-Za-z0-9_\-]{8,}"),"[REDACTED_NVAPI_KEY]"),(re.compile(r"(?i)\bBearer\s+[^\s,;]+"),"Bearer [REDACTED]"),(re.compile(r"(?i)([?&](?:api[_-]?key|token|access_token|auth|authorization|key)=)[^&#\s]+"),r"\1[REDACTED]"))
def redact_secrets(text:Any)->Any:
 if text is None:return None
 result=str(text)
 for pattern,replacement in _PATTERNS:result=pattern.sub(replacement,result)
 return result
