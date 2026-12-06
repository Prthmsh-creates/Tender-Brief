"""Run the full extraction on a folder of tender files and print a readable summary.

Usage (from the project folder):
    python scripts/run_extraction.py "C:\\path\\to\\tender_folder"

Needs GEMINI_API_KEY in your .env file. The full result is saved to output/result.json
(that file contains tender data: keep it private and delete it when done).
"""
import json
import mimetypes
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app.extract.pipeline import run_extraction
from app.ingest.ingest_pack import ingest_session
from app.security.session_store import SessionStore, StoredFile
from app.security.validators import validate_pack


def run(paths, llm, progress=lambda stage, pct: print(f"[{pct:3d}%] {stage}")):
    items = []
    for p in paths:
        with open(p, "rb") as fh:
            items.append((os.path.basename(p), mimetypes.guess_type(p)[0] or "", fh.read()))
    accepted, rejected = validate_pack(items)
    for r in rejected:
        print(f"REJECTED {r['name']}: {r['reason']}")

    store = SessionStore()
    session = store.create()
    for v in accepted:
        session.files[v.file_id] = StoredFile(v.file_id, v.display_name, v.kind, v.data)
    reports = ingest_session(session)
    try:
        return run_extraction(session, llm, {r.file_id: r for r in reports}, progress)
    finally:
        store.purge(session.session_id)      # wipe uploaded bytes from memory, like the real app


def _val(p):
    v = p["value"] if p["value"] is not None else p["value_text"]
    if p["value_max"] is not None:
        v = f"{v} to {p['value_max']}"
    std = f"  (= {p['value_std']:g} {p['unit_std']})" if p.get("value_std") is not None and p["unit"] != p["unit_std"] else ""
    return f"{v} {p['unit'] or ''}".strip() + std


def _money(v):
    return f"{v:,.2f}".rstrip("0").rstrip(".")


def summarise(r):
    print("\n" + "=" * 70)
    print(f"TENDER: {r['tender']['title']} | {r['tender']['issuer']} | {r['tender']['tender_number']}")
    print("\nFILES:", ", ".join(f"{f['name']} [{f['role']}]" for f in r["files"]))
    print("\n--- PART A: PUMPS ---")
    for pump in r["pumps"]:
        q = pump["quantity"]
        print(f"\n{pump['pump_id']}  {pump['pump_type']}  QTY {q['value']} {q['unit']}  tags={pump['tags']}")
        for p in pump["parameters"]:
            flag = f"   !! {','.join(p['checks'])}" if p["checks"] else ""
            if p["status"] == "not_stated":
                print(f"    {p['label']}: NOT STATED IN TENDER")
            else:
                qual = f" ({p['qualifier']})" if p["qualifier"] else ""
                print(f"    {p['label']}{qual}: {_val(p)}  [{p['status']}]{flag}")
        for s in pump["special_requirements"]:
            print(f"    * special: {s['text']}")
    if r["excluded_items"]:
        print("\nEXCLUDED:", "; ".join(f"{x['name']} ({x['reason']})" for x in r["excluded_items"]))
    if r["non_pump_items"]:
        print("NON-PUMP:", "; ".join(x["name"] for x in r["non_pump_items"]))
    print("\n--- PART B: CONDITIONS ---")
    for sev in ("CRITICAL", "ROUTINE"):
        for c in (c for c in r["conditions"] if c["severity"] == sev):
            amt = f" [{_money(c['value'])} {c['unit']}]" if c["value"] is not None else (f" [{c['value_text']}]" if c["value_text"] else "")
            print(f"  {sev:8} {c['category']:14} {c['title']}{amt}")
    print("\n--- CONFLICTS / CHANGES ---")
    for c in r["conflicts"]:
        print(f"  {c['kind']}: {c['description']}")
    print(f"\nMISSING VALUES: {len(r['missing_data'])}")
    ev = [e for pump in r["pumps"] for p in pump["parameters"] for e in p["evidence"]]
    print(f"Pump-parameter quotes verified in documents: {sum(e['verified'] for e in ev)} of {len(ev)}")
    for w in r["warnings"]:
        print("WARNING:", w)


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
    if not paths:
        print("No files found at that path.")
        return
    try:
        result = run(paths, GeminiLLM())
    except LLMError as e:
        print("STOPPED:", e)
        return
    os.makedirs(os.path.join(ROOT, "output"), exist_ok=True)
    out = os.path.join(ROOT, "output", "result.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=2, ensure_ascii=False)
    summarise(result)
    print(f"\nFull result saved to: {out}")


if __name__ == "__main__":
    main()
