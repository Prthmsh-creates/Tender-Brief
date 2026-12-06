"""Shows exactly what the AI READ from every scanned page and image in a tender folder.
Use it to check that drawings and scans are being understood.

    python scripts/show_transcripts.py "C:\\path\\to\\tender_folder"
"""
import mimetypes
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app.extract.context_builder import transcribe_image_pages
from app.ingest.ingest_pack import ingest_session
from app.security.session_store import SessionStore, StoredFile
from app.security.validators import validate_pack


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        from dotenv import load_dotenv
        load_dotenv(os.path.join(ROOT, ".env"))
    except ImportError:
        pass
    from app.extract.llm_client import GeminiLLM, LLMError
    paths = [os.path.join(rt, n) for a in sys.argv[1:] if os.path.isdir(a)
             for rt, _, names in os.walk(a) for n in sorted(names)] + [a for a in sys.argv[1:] if os.path.isfile(a)]
    items = [(os.path.basename(p), mimetypes.guess_type(p)[0] or "", open(p, "rb").read()) for p in paths]
    accepted, rejected = validate_pack(items)
    store = SessionStore()
    s = store.create()
    for v in accepted:
        s.files[v.file_id] = StoredFile(v.file_id, v.display_name, v.kind, v.data)
    ingest_session(s)
    targets = [p for p in s.pages if p.image_png and not p.text.strip()]
    print(f"{len(targets)} image/scanned page(s) need AI reading.\n")
    warnings = []
    try:
        transcribe_image_pages(s.pages, GeminiLLM(), warnings)
    except LLMError as e:
        print("STOPPED:", e)
        return
    for p in targets:
        print("=" * 70)
        print(f"{p.file_name} | {p.locator} | {len(p.text)} characters read")
        print(p.text[:3000] or "(nothing)")
    for w in warnings:
        print("WARNING:", w)
    store.purge(s.session_id)


if __name__ == "__main__":
    main()
