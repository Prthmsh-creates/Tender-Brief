
# Tender Brief

A web tool built for sales engineers at pump manufacturing companies. Upload a tender pack (PDFs, Excel sheets, drawings, images) and get a structured extraction of technical pump requirements and commercial bidding conditions without reading hundreds of pages manually. (Can make necessary changes to fit other types of tenders too..)

## Features

* **Part A: Pump Technical Specifications** — Extracts every required pump model, quantities, and key engineering parameters (flow rate, head, power, liquid properties, construction materials). Splits values and units into clean database fields and adds standard unit conversions ($m^3/h$, $m$, $bar$, $kW$).
* **Part B: Commercial & Bidding Conditions** — Categorizes eligibility rules, required documents, submission deadlines, deposits (EMD), payment terms, and penalties. Separates **CRITICAL** disqualification risks from routine terms.
* **Conflicts & Missing Data Tracking** — Highlights corrigendum overrides, outdated/superseded documents, mismatches across files, and explicitly flags missing parameters as `"NOT STATED IN TENDER"`. Never invents or assumes values.
* **Source Verification & Traceability** — Click any extracted number or clause to see its source file, page/sheet number, clause reference, and exact text snippet.

---

## Quick Start (Windows)

### Prerequisites

* **Python:** Version 3.10 or newer (ensure "Add Python to PATH" is checked during installation).
* **Gemini API Key:** Get a key from [Google AI Studio](https://aistudio.google.com/apikey).

### Installation & Run

1. Open PowerShell in the project root folder and set up a virtual environment:
```powershell
python -m venv venv
.\venv\Scripts\activate
pip install -r requirements.txt

```


2. Set up your environment file:
* Copy `.env.example` to `.env`.
* Open `.env` and paste your API key:
```env
GEMINI_API_KEY=your_actual_api_key_here
GEMINI_MODEL=gemini-3.8-flash
GEMINI_CONCURRENCY=1

```




3. Start the application:
* Double-click `start.bat`, or run:
```powershell
python run.py

```


* Open your web browser to `[http://127.0.0.1:8000](http://127.0.0.1:8000)`.


4. Upload your tender files and click **Analyse**.

*(For macOS / Linux: Use `source venv/bin/activate` and `python3 run.py`.)*

---

## Dashboard Overview

| Tab | What It Shows |
| --- | --- |
| **Upload & Pack Overview** | File processing status, detected file roles (Main Tender, Corrigendum, BOQ, Annexure), and readability logs. |
| **Pumps (Part A)** | Individual pump specification sheets categorized by duty, hydraulic performance, materials, and motor details. |
| **Conditions (Part B)** | Categorized bidding rules, highlighted by severity (`CRITICAL` vs. `ROUTINE`). |
| **Conflicts & Missing Data** | Discrepancies across files, corrigendum updates, unverified quotes, and missing standard fields. |
| **Export & Security** | Data clearance controls and downloads for structured JSON and formatted CSV files. |

---

## Architecture & Code Structure

The project is structured into clear, single-responsibility modules:

* `app/security/` — File upload validation (MIME types, size limits, zip-bomb checks) and in-memory session cleanup.
* `app/ingest/` — Parsing logic for digital PDFs, Excel spreadsheets, and scanned images.
* `app/extract/` — Page transcription, prompt construction, Gemini API calls, and step-by-step pipeline execution.
* `app/verify/` — Plain-code post-processing: standardizing units, verifying exact string quotes against source text, checking sanity rules, and computing missing fields.
* `app/schema/` — Pydantic models defining strict JSON output schemas and CSV exporter functions.
* `app/main.py` & `app/service.py` — FastAPI routes and background processing logic.

---

## Data Privacy & Security

* **In-Memory Operations:** Files and analysis results exist strictly in memory during an active session. Uploaded files are discarded immediately after processing.
* **Session Protection:** Session data auto-expires after 1 hour of inactivity, or can be cleared manually using the **Clear Session** button.
* **Formula Injection Guard:** CSV exports automatically escape formulas to prevent spreadsheet execution risks.
* **No API Key or Document Logging:** Raw document text, extracted snippets, and API keys are never written to local system logs.

---

## Verification & CLI Testing

Run offline unit tests (uses a mock LLM interface; no API key required):

```powershell
pytest

```

Run CLI tools on a local tender folder:

* Test full extraction via CLI: `python scripts/run_extraction.py "C:\path\to\tender_folder"`
* Inspect raw file extraction without AI: `python scripts/inspect_pack.py "C:\path\to\tender_folder"`
* Check environment installation: `python scripts/check_install.py`
