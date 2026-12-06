"""Checks that every project file is in the right folder and every library is installed.
Run from the project folder:   python scripts/check_install.py"""
import importlib
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILES = """app/config.py app/main.py app/service.py
app/security/validators.py app/security/session_store.py
app/ingest/page_model.py app/ingest/image_utils.py app/ingest/ocr.py app/ingest/pdf_reader.py
app/ingest/excel_reader.py app/ingest/image_reader.py app/ingest/ingest_pack.py
app/schema/models.py app/schema/llm_outputs.py app/schema/parameter_catalogue.py app/schema/export.py
app/extract/llm_client.py app/extract/prompts.py app/extract/context_builder.py app/extract/pipeline.py
app/verify/units.py app/verify/evidence_check.py app/verify/missing_data.py app/verify/sanity_rules.py app/verify/grouping.py
static/index.html static/app.css static/app.js static/fonts/inter-400.woff static/fonts/crimson-400.woff static/fonts/anonpro-400.woff run.py requirements.txt .env.example""".split()
LIBS = ["fastapi", "uvicorn", "multipart", "pydantic", "fitz", "openpyxl", "PIL", "pytesseract", "google.genai", "dotenv"]


def main():
    problems = 0
    for f in FILES:
        if not os.path.isfile(os.path.join(ROOT, *f.split("/"))):
            print("MISSING FILE:", f)
            problems += 1
    for lib in LIBS:
        try:
            importlib.import_module(lib)
        except Exception:
            print("MISSING LIBRARY:", lib, "(run: pip install -r requirements.txt)")
            problems += 1
    if not os.path.isfile(os.path.join(ROOT, ".env")):
        print("NOTE: no .env file yet. Copy .env.example to .env and add GEMINI_API_KEY.")
    sys.path.insert(0, ROOT)
    try:
        importlib.import_module("app.main")
    except Exception as e:
        print("The app could not be loaded:", type(e).__name__, e)
        problems += 1
    print("All good." if not problems else f"{problems} problem(s) found.")


if __name__ == "__main__":
    main()
