"""Web routes only. Real work happens in service.py. Every API call identifies the session
with the X-Session-Id header (a random 256-bit token), never in the URL."""
import logging
import threading
import time
from pathlib import Path
from typing import List

from fastapi import FastAPI, File, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from app.config import LIMITS, get_api_key, get_model_name
from app.extract.llm_client import GeminiLLM
from app.schema.export import EXPORTS
from app.security.session_store import SessionStore
from app.service import AppService

logging.basicConfig(level=logging.WARNING)   # never INFO/DEBUG: nothing about tender content is logged
STATIC = Path(__file__).resolve().parent.parent / "static"

store = SessionStore()
service = AppService(store, GeminiLLM)
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)   # no public API explorer


def _janitor():
    """Wipes sessions that were left idle (browser closed without pressing Purge)."""
    while True:
        time.sleep(60)
        store.purge_expired()


threading.Thread(target=_janitor, daemon=True).start()

CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; "
       "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")


@app.middleware("http")
async def security_headers(request: Request, call_next):
    length = request.headers.get("content-length")
    if length and length.isdigit() and int(length) > LIMITS.max_total_bytes + 2_000_000:
        return JSONResponse({"detail": "The upload is too large."}, status_code=413)
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = CSP
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"   # results must never be cached by the browser
    return response


def _session(x_session_id: str):
    s = store.get(x_session_id) if x_session_id else None
    if s is None:
        raise HTTPException(404, "This session has expired or was cleared. Please upload your files again.")
    return s


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/config")
def config():
    return {"key_configured": bool(get_api_key()), "model": get_model_name(), "max_files": LIMITS.max_files,
            "max_file_mb": LIMITS.max_file_bytes // (1024 * 1024), "session_minutes": LIMITS.session_ttl_seconds // 60}


@app.post("/api/upload")
async def upload(files: List[UploadFile] = File(...)):
    uploads, skipped = [], []
    for i, f in enumerate(files):
        if i >= LIMITS.max_files + 5:                         # do not even read a flood of files
            skipped.append({"name": f.filename or "unnamed", "reason": "Too many files in one upload."})
            continue
        data = await f.read(LIMITS.max_file_bytes + 1)         # +1 so the validator can see "too big"
        uploads.append((f.filename or "unnamed", f.content_type or "", data))
    session, accepted, rejected = service.create_session(uploads)
    if session is None:
        return JSONResponse({"session_id": None, "files": [], "rejected": rejected + skipped}, status_code=422)
    return {"session_id": session.session_id, "files": accepted, "rejected": rejected + skipped}


@app.post("/api/analyze")
def analyze(x_session_id: str = Header(default="")):
    s = _session(x_session_id)
    if not service.start(s):
        raise HTTPException(409, "An analysis is already running, or there are no files to analyse.")
    return {"started": True}


@app.get("/api/status")
def status(x_session_id: str = Header(default="")):
    return service.status(_session(x_session_id))


@app.get("/api/result")
def result(x_session_id: str = Header(default="")):
    s = _session(x_session_id)
    if s.state != "done" or s.result is None:
        raise HTTPException(409, "The result is not ready yet.")
    return s.result


@app.get("/api/export/{kind}")
def export(kind: str, x_session_id: str = Header(default="")):
    s = _session(x_session_id)
    if kind not in EXPORTS or s.result is None:
        raise HTTPException(404, "Nothing to export.")
    build, mime, filename = EXPORTS[kind]
    return Response(build(s.result), media_type=mime,
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@app.delete("/api/session")
def purge(x_session_id: str = Header(default="")):
    return {"purged": store.purge(x_session_id)}


app.mount("/static", StaticFiles(directory=STATIC), name="static")
