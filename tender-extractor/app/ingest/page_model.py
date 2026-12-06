"""The one shape every reader produces: a list of Page objects.

Why? Downstream code (LLM extraction, evidence check, UI) should not care
whether text came from a PDF, a sheet or a photo. Each Page also remembers
WHERE it came from, which is what powers the 'Show where this came from' drawer.
"""
from dataclasses import dataclass, field
from typing import List, Optional


class IngestError(Exception):
    """A file could not be read. The message is safe to show to the user."""


@dataclass
class Page:
    file_id: str
    file_name: str
    kind: str                       # pdf | xlsx | png | jpg
    locator: str                    # human label: "p. 3" or "Sheet 'BOQ' rows 1-50"
    page_no: Optional[int] = None
    sheet: Optional[str] = None
    text: str = ""
    text_source: str = "digital"    # digital | ocr | none
    image_png: Optional[bytes] = None  # kept only if a vision model should also look at it
    ocr_fallback: str = ""          # basic OCR text; used ONLY if the AI cannot read the image
    notes: List[str] = field(default_factory=list)


@dataclass
class FileIngestReport:
    file_id: str
    display_name: str
    kind: str
    status: str                     # ok | partial | failed
    page_count: int = 0
    message: str = ""
