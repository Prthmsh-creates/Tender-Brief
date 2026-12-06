"""XLSX -> Page list. Each sheet is cut into row-chunks so no chunk is huge.

Each row is written as 'R12: a | b | c'. The row number becomes the evidence
locator (e.g. "Sheet 'BOQ' rows 13-62"), so the user can find it in Excel.

For tables of measurements (e.g. 12 monthly lab results) we also compute min/max/mean IN CODE.
AI models are unreliable at arithmetic over many rows, and a database needs exact numbers.
"""
import datetime
import io

from app.config import LIMITS
from app.ingest.page_model import IngestError, Page

HIDDEN_NOTE = "[HIDDEN SHEET - may be a draft or superseded; prefer visible sheets]\n"
STATS_NOTE = ("[COMPUTED BY THE TOOL from the numeric columns of this sheet. These are calculations, "
              "not quotations from the tender.]\n")


def _fmt(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))          # 1250.0 -> 1250
    if isinstance(v, (datetime.datetime, datetime.date)):
        return v.isoformat()
    return str(v).replace("\n", " ").strip()


def _is_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _find_header(rows):
    """The header is the first text-heavy row (3+ cells) that is followed by a row with numbers.
    Title rows ('Water Testing Laboratory') have fewer cells or no numbers below them."""
    for i, (_, cells) in enumerate(rows[:40]):
        filled = [c for c in cells if c not in (None, "")]
        if len(filled) < 3 or sum(isinstance(c, str) for c in filled) < 0.6 * len(filled):
            continue
        if i + 1 < len(rows) and any(_is_num(c) for c in rows[i + 1][1]):
            return i
    return None


def _column_stats(rows):
    h = _find_header(rows)
    if h is None:
        return []
    header, data = rows[h][1], [cells for _, cells in rows[h + 1:]]
    lines = []
    for col, name in enumerate(header):
        if not isinstance(name, str) or not name.strip():
            continue
        vals = [r[col] for r in data if col < len(r) and r[col] not in (None, "")]
        nums = [v for v in vals if _is_num(v)]
        if len(nums) < 3 or len(nums) < 0.7 * len(vals):
            continue
        first = nums[0]
        if float(first).is_integer() and nums == list(range(int(first), int(first) + len(nums))):
            continue                                  # 1,2,3... serial numbers are not measurements
        lines.append(f"{' '.join(name.split())}: count={len(nums)}, min={min(nums):g}, "
                     f"max={max(nums):g}, mean={sum(nums) / len(nums):.3g}")
    return lines


def read_xlsx(file_id: str, file_name: str, data: bytes):
    import openpyxl

    try:
        # data_only=True gives the last calculated value, not the formula text.
        # read_only=True streams rows, so big sheets do not blow up memory.
        wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=True)
    except Exception:
        raise IngestError("The Excel file could not be opened. It may be corrupted.")

    pages = []
    for ws in wb.worksheets:
        rows, truncated = [], False
        for n, row in enumerate(ws.iter_rows(values_only=True), start=1):
            if n > LIMITS.max_sheet_rows:
                truncated = True
                break
            cells = list(row[: LIMITS.max_sheet_cols])
            while cells and cells[-1] in (None, ""):
                cells.pop()                           # trim empty trailing cells
            if cells:
                rows.append((n, cells))               # blank rows are skipped
        if not rows:
            continue
        header_line = " | ".join(_fmt(c) for c in rows[0][1])
        prefix = HIDDEN_NOTE if ws.sheet_state != "visible" else ""   # hidden sheets are often old drafts
        for i in range(0, len(rows), LIMITS.rows_per_chunk):
            chunk = rows[i:i + LIMITS.rows_per_chunk]
            body = "\n".join(f"R{n}: " + " | ".join(_fmt(c) for c in cells) for n, cells in chunk)
            head = f"[HEADER ROW] {header_line}\n" if i > 0 else ""
            pages.append(Page(file_id, file_name, "xlsx", f"Sheet '{ws.title}' rows {chunk[0][0]}-{chunk[-1][0]}",
                              sheet=ws.title, text=prefix + head + body))
        stats = _column_stats(rows)
        if stats:
            pages.append(Page(file_id, file_name, "xlsx", f"Sheet '{ws.title}' column statistics", sheet=ws.title,
                              text=prefix + STATS_NOTE + "\n".join(stats)))
        if truncated:
            pages[-1].notes.append(f"Sheet '{ws.title}' was cut off after {LIMITS.max_sheet_rows} rows.")
    wb.close()

    if not pages:
        raise IngestError("The Excel file has no readable data.")
    return pages
