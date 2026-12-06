"""Try the file-reading step on your own files. No API key or LLM needed.

Usage (run from the project folder, the one that contains "app" and "scripts"):
    python scripts/inspect_pack.py "C:\\path\\to\\tender_folder"
    python scripts/inspect_pack.py file1.pdf file2.xlsx drawing.png

It prints, per file, whether it could be read and a short preview of each page,
so you can check that tables, scans and spreadsheets come out sensibly.
"""
import mimetypes
import os
import sys

# Make "import app..." work no matter where this script is launched from.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.ingest.ingest_pack import ingest_session
from app.security.session_store import SessionStore, StoredFile
from app.security.validators import validate_pack


def collect_paths(args):
    """Accepts files and folders. Folders are searched including subfolders,
    and we say so loudly when nothing is found (silent failures are confusing)."""
    paths = []
    for a in args:
        if os.path.isdir(a):
            found = [os.path.join(root, n) for root, _, names in os.walk(a) for n in sorted(names)]
            print(f"Folder {a}: {len(found)} file(s) found")
            paths += found
        elif os.path.isfile(a):
            paths.append(a)
        else:
            print(f"PATH NOT FOUND: {a}  (check spelling; in PowerShell try: dir \"{a}\")")
    if not paths:
        print("No files to read. Nothing was processed.")
    return paths


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # Windows consoles

    items = []
    for p in collect_paths(sys.argv[1:]):
        with open(p, "rb") as fh:
            items.append((os.path.basename(p), mimetypes.guess_type(p)[0] or "", fh.read()))

    accepted, rejected = validate_pack(items)
    for r in rejected:
        print(f"REJECTED  {r['name']}: {r['reason']}")

    store = SessionStore()
    session = store.create()
    for v in accepted:
        session.files[v.file_id] = StoredFile(v.file_id, v.display_name, v.kind, v.data)

    reports = ingest_session(session)
    print("\n=== FILE REPORT ===")
    for r in reports:
        print(f"{r.status.upper():8} {r.display_name}  ({r.page_count} pages/chunks) {r.message}")

    print("\n=== PAGE PREVIEWS ===")
    for pg in session.pages:
        preview = pg.text[:300].replace("\n", " / ")
        if not preview and pg.image_png:
            preview = f"(image page: the AI will read it during analysis; basic OCR found {len(pg.ocr_fallback)} characters)"
        print(f"\n[{pg.file_name} | {pg.locator} | source={pg.text_source}]\n  {preview or '(no text)'}")

    store.purge(session.session_id)  # wipe memory, as the real app does


if __name__ == "__main__":
    main()
