"""All limits and settings live here so they are easy to find, explain and change.

Why centralise? Security limits (file size, page counts, zip-bomb ratios) are
the kind of numbers a reviewer will ask about. One file = one answer.
"""
import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Limits:
    # --- upload limits (stop huge or abusive uploads) ---
    max_files: int = 15
    max_file_bytes: int = 60 * 1024 * 1024
    max_total_bytes: int = 250 * 1024 * 1024
    # --- PDF ---
    max_pdf_pages: int = 600
    # --- XLSX is a zip file, so we guard against "zip bombs" ---
    max_xlsx_entries: int = 2000
    max_xlsx_uncompressed: int = 400 * 1024 * 1024
    max_xlsx_ratio: int = 200          # uncompressed / compressed
    # --- images ---
    max_image_pixels: int = 60_000_000  # decompression-bomb guard
    max_image_side: int = 2000          # downscale before sending to the vision model
    # --- spreadsheet reading ---
    max_sheet_rows: int = 5000
    max_sheet_cols: int = 60
    rows_per_chunk: int = 50
    # --- scanned-page detection / rendering ---
    min_text_chars_per_page: int = 40   # fewer characters than this = treat as scanned
    render_dpi: int = 150
    # --- sessions ---
    session_ttl_seconds: int = 60 * 60  # auto-purge after 1 hour of inactivity


LIMITS = Limits()

IS_DEVELOPMENT = os.environ.get("APP_ENV", "production").lower() == "development"


def get_api_key() -> str:
    """Read the key from the environment only. Never hard-code or log it."""
    return os.environ.get("GEMINI_API_KEY", "")


def get_concurrency() -> int:
    """How many AI calls may run at the same time for one tender. More = faster, but free
    tiers have per-minute limits. Override with GEMINI_CONCURRENCY in .env."""
    try:
        return max(1, min(10, int(os.environ.get("GEMINI_CONCURRENCY", "1"))))
    except ValueError:
        return 4


def get_model_name() -> str:
    """Model id is configurable so you can switch without touching code.
    Check Google AI Studio for which models your free tier allows."""
    return os.environ.get("GEMINI_MODEL", "gemini-3.8-flash")
