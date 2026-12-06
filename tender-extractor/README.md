# Tender Brief

Upload a tender pack (PDFs, Excel sheets, photos of drawings) and get back, without reading every page:

* **Part A, pumps:** every pump type with its quantity and the technical parameters a pump-selection tool needs.
  Numbers and units are separate fields, and a standard-unit copy (m3/h, m, bar, kW...) is added so tenders can be compared.
* **Part B, bid conditions:** eligibility, documents, deadlines, deposits, penalties, payment, site and legal terms.
  Critical items (can disqualify the bid, hard deadlines, money at stake) are separated from routine ones.
* **Conflicts and missing data:** corrigendum changes, superseded or draft sources, documents that disagree,
  values that look unrealistic, and everything the tender does **not** state ("NOT STATED IN TENDER"). Nothing is guessed.
* Click any value to see **where it came from**: file, page or sheet, clause, and the exact quote.

## Quick start (Windows)

1. Install Python 3.10 or newer from python.org (tick "Add Python to PATH").
2. Open PowerShell in this folder and run:
   ```
   python -m venv venv
   venv\Scripts\activate
   pip install -r requirements.txt
   ```
3. Get a free key at https://aistudio.google.com/apikey. Copy `.env.example` to `.env` and paste the key after `GEMINI_API_KEY=`.
4. Start the app: double-click `start.bat`, or run `python run.py`. Your browser opens at http://127.0.0.1:8000.
5. Drop in all the tender files and press **Analyse**. A pack takes a few minutes.
6. Check your installation any time with `python scripts/check_install.py`.

Fonts (Inter, Crimson Text, Anonymous Pro; SIL Open Font License) are bundled in `static/fonts` and load from this app, never from the internet.

Optional: install Tesseract OCR (UB Mannheim build for Windows) and add it to PATH. It lets the app straighten
rotated scans before they are read. Without it, scanned pages and drawings are still read by Gemini.

macOS / Linux: same steps, using `source venv/bin/activate` and `python3 run.py`.

## Speed and scanned documents

* The AI steps that do not depend on each other run in parallel (default 4 at a time, `GEMINI_CONCURRENCY` in `.env`),
  and extended "thinking" is switched off because extraction does not need it. If Google is briefly busy the app retries by itself.
* Scanned PDFs and photos are **read by the AI directly from the page image** (rotated or tilted pages are fine).
  Basic OCR is kept only as a fallback if the AI cannot read a page. The Pack overview shows, for every file, how many pages
  were read from images and how many had no readable text, so a scanned file is never silently ignored.
* A file that only describes existing equipment "for reference only" is deliberately **not** turned into a pump requirement.
  It appears under "Left out of the pump list on purpose" with the reason.

## How to read the screen

| Section | What you see |
|---|---|
| Upload & Pack Overview | The files, what each one is (main tender, corrigendum, annexure...) and whether it could be read |
| Pumps (Part A) | One page per pump, grouped into duty, liquid, construction, motor, site, standards, special requirements |
| Conditions (Part B) | Bid conditions grouped by topic, critical ones first, with the reason they are critical |
| Conflicts & Missing Data | Corrigendum changes, old sources, disagreements, unrealistic values, values not stated |
| Export & Security | Downloads (JSON and three CSV files) and how your data is handled |

Badges: **CRITICAL** and **ROUTINE** for conditions, **NOT STATED IN TENDER** for missing values, **AMENDED** for values changed
by a corrigendum, **CHECK** for values the tool could not fully verify (click it to see why).

## Output format (for databases)

`tender_result.json` follows one fixed schema (`app/schema/models.py`, `schema_version` is included):

* `pumps[]`: `pump_type`, `quantity {value, unit}`, `parameters[]`, `special_requirements[]`
* each parameter: `key` (fixed catalogue in `parameter_catalogue.py`), `value`, `value_max`, `value_text`, `unit`,
  `value_std`, `unit_std`, `status` (stated, not_stated, amended, conflicting), `qualifier` (rated, minimum...), `checks`, `evidence[]`
* `conditions[]`: `category`, `severity`, `critical_type`, `severity_reason`, `value`, `unit`, `evidence[]`
* `conflicts[]`, `missing_data[]`, `excluded_items[]`, `non_pump_items[]`, `common_requirements[]`, `files[]`, `warnings[]`
* every `evidence` item has `file_name`, `locator` (page or sheet rows), `clause`, `snippet` and `verified`

The CSV files are long tables with the tender number on every row, so results from many tenders can be stacked and queried together.

## How it works (module map)

| Step | Module |
|---|---|
| Validate uploads (type, size, zip bombs, filenames) | `app/security/validators.py` |
| In-memory sessions and purge | `app/security/session_store.py` |
| Read PDF, Excel, images; OCR fallback; computed Excel column statistics | `app/ingest/` |
| Transcribe scanned pages and drawings with Gemini | `app/extract/context_builder.py` |
| All instructions given to the AI | `app/extract/prompts.py` |
| Gemini calls, retries, mock for tests | `app/extract/llm_client.py` |
| Order of the extraction steps | `app/extract/pipeline.py` |
| Check quotes exist, convert units, flag unrealistic values, add missing-data markers, merge duplicates | `app/verify/` |
| Output schema and exports | `app/schema/` |
| Web routes and background job | `app/main.py`, `app/service.py` |
| Interface | `static/` |

Why several small AI calls: each answer stays short, each task has one job, and one failure does not lose the rest.
Why checks in plain code: unit conversion, statistics and quote checking must be exact and explainable.

## Security and privacy

* Files and results live **in memory only**. The originals are dropped as soon as the result exists; **Clear session** wipes everything at once; idle sessions expire after 60 minutes.
  (The web server may hold a very large upload in a temporary file until the upload request ends.)
* Uploads are checked by content, not just name: extension, MIME type, magic bytes, size and count limits, filename sanitising,
  zip-bomb and macro checks for Excel, pixel limits for images, password-protected or corrupt files are reported, never crash the pack.
* Tender text is **untrusted data**. It is placed inside a delimited block, the AI is told never to follow instructions found there,
  delimiter look-alikes are stripped, and every extracted value must come with a quote that is verified against the real text.
* The web page inserts tender text as plain text only, and a strict Content-Security-Policy blocks injected scripts.
* CSV exports defuse spreadsheet formulas.
* No tender text, quotes or API keys are logged. The key comes from `.env` (git-ignored) and is never in the code.
* The app listens on `127.0.0.1` by default (this computer only). It has **no login**: if you host it for others, put it behind authentication.
* **Page text and images are sent to Google Gemini.** The free tier may use submitted content to improve Google products. Use a paid key for real confidential tenders.

## Limitations

* AI can still misread. Quotes are verified, but a quote can be real and still be misunderstood. Read the CRITICAL items against the original.
* Text read from images is verified approximately, not exactly.
* The whole pack is sent in each AI step, so the limit is about 600k tokens (roughly 1,500 pages). Free-tier rate limits can slow large packs.
* Unfamiliar units are shown as written and flagged; they are not converted.
* Formula cells in Excel are read as their last saved value.
* Tested mainly on English tenders.

## Tests

`python -m unittest discover -s tests -v` (no API key needed; the AI is replaced by a mock).

## Command-line tools

* `python scripts/run_extraction.py "<folder>"` runs the full extraction and prints a summary (saves `output/result.json`; keep it private).
* `python scripts/show_transcripts.py "<folder>"` shows exactly what the AI read from each scanned page and image.
* `python scripts/inspect_pack.py "<folder>"` shows how each file is read, without any AI.
