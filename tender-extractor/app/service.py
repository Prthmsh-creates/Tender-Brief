"""Application logic between the web routes and the extraction pipeline.

main.py only wires URLs to these methods, so everything important can be tested
without a web server.
"""
import gc
import logging
import threading

from app.extract.llm_client import LLMError
from app.extract.pipeline import run_extraction
from app.ingest.ingest_pack import ingest_session
from app.security.session_store import SessionStore, StoredFile
from app.security.validators import validate_pack

log = logging.getLogger("tender.service")


class AppService:
    def __init__(self, store: SessionStore, llm_factory, max_parallel: int = 2):
        self.store = store
        self.llm_factory = llm_factory
        # A shared free API key has rate limits, so only a few analyses run at once; others wait.
        self._slots = threading.BoundedSemaphore(max_parallel)

    def create_session(self, uploads):
        """uploads: [(name, mime, bytes)] -> (session or None, accepted_files, rejected_files)."""
        accepted, rejected = validate_pack(uploads)
        if not accepted:
            return None, [], rejected
        session = self.store.create()
        for v in accepted:
            session.files[v.file_id] = StoredFile(v.file_id, v.display_name, v.kind, v.data)
        files = [{"file_id": v.file_id, "name": v.display_name, "kind": v.kind, "size": len(v.data)} for v in accepted]
        return session, files, rejected

    def start(self, session) -> bool:
        if session.state in ("queued", "running") or not session.files:
            return False
        session.state, session.stage, session.pct, session.error = "queued", "Waiting to start", 0, ""
        threading.Thread(target=self._run, args=(session,), daemon=True).start()
        return True

    def _run(self, session) -> None:
        with self._slots:
            session.state = "running"
            try:
                llm = self.llm_factory()
                session.stage, session.pct = "Reading your files", 2
                reports = ingest_session(session)
                result = run_extraction(
                    session, llm, {r.file_id: r for r in reports},
                    progress=lambda stage, pct: (setattr(session, "stage", stage), setattr(session, "pct", pct)))
                session.result, session.state = result, "done"
            except LLMError as e:
                session.state, session.error = "error", str(e)
            except Exception as e:
                # Log only the error TYPE: messages can contain document text.
                log.warning("analysis failed type=%s", type(e).__name__)
                session.state, session.error = "error", "Something went wrong while analysing this pack. Please try again."
            finally:
                # Uploaded files are no longer needed once the result exists: drop them from memory now.
                session.pages.clear()
                session.files.clear()
                gc.collect()

    @staticmethod
    def status(session) -> dict:
        return {"state": session.state, "stage": session.stage, "pct": session.pct, "error": session.error}
