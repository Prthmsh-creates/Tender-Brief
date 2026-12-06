"""In-memory session store. Nothing is written to disk.

Why memory only? Tender packs are confidential. If the process stops, the data
is gone. The user can also purge on demand; a timer purges idle sessions.
"""
import gc
import secrets
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from app.config import LIMITS


@dataclass
class StoredFile:
    file_id: str
    display_name: str
    kind: str
    data: bytes


@dataclass
class Session:
    session_id: str
    last_access: float = field(default_factory=time.time)
    files: Dict[str, StoredFile] = field(default_factory=dict)
    pages: List[Any] = field(default_factory=list)   # filled by ingestion
    result: Optional[dict] = None                      # filled by extraction
    state: str = "idle"                                # idle | queued | running | done | error
    stage: str = ""                                    # human-readable progress text
    pct: int = 0
    error: str = ""


class SessionStore:
    def __init__(self, ttl_seconds: int = LIMITS.session_ttl_seconds):
        self._sessions: Dict[str, Session] = {}
        self._lock = threading.Lock()
        self._ttl = ttl_seconds

    def create(self) -> Session:
        # 256 bits of randomness: the id itself is the access token.
        sid = secrets.token_urlsafe(32)
        s = Session(session_id=sid)
        with self._lock:
            self._sessions[sid] = s
        return s

    def get(self, session_id: str) -> Optional[Session]:
        with self._lock:
            s = self._sessions.get(session_id)
            if s:
                s.last_access = time.time()
            return s

    def purge(self, session_id: str) -> bool:
        with self._lock:
            s = self._sessions.pop(session_id, None)
        if s is None:
            return False
        # Drop every reference so the bytes can be freed, then ask Python to collect now.
        s.files.clear()
        s.pages.clear()
        s.result = None
        del s
        gc.collect()
        return True

    def purge_expired(self) -> int:
        cutoff = time.time() - self._ttl
        with self._lock:
            old = [sid for sid, s in self._sessions.items() if s.last_access < cutoff]
        return sum(1 for sid in old if self.purge(sid))
