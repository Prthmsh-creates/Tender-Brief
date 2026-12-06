"""Turns a session's stored files into Pages, one file at a time.

Key rule: a broken file must never crash the pack. Each file is wrapped so a
failure becomes a clear message in the report, and the other files continue.
"""
import logging

from app.ingest.page_model import FileIngestReport, IngestError

log = logging.getLogger("tender.ingest")


def _read(f):
    # Lazy imports: a missing optional library only affects its own file type.
    if f.kind == "pdf":
        from app.ingest.pdf_reader import read_pdf
        return read_pdf(f.file_id, f.display_name, f.data)
    if f.kind == "xlsx":
        from app.ingest.excel_reader import read_xlsx
        return read_xlsx(f.file_id, f.display_name, f.data)
    from app.ingest.image_reader import read_image
    return read_image(f.file_id, f.display_name, f.kind, f.data)


def ingest_session(session):
    """Fills session.pages and returns one FileIngestReport per file."""
    reports, all_pages = [], []
    for f in session.files.values():
        try:
            pages = _read(f)
            notes = [n for p in pages for n in p.notes]
            status = "partial" if notes else "ok"
            msg = notes[0] if notes else ""
            reports.append(FileIngestReport(f.file_id, f.display_name, f.kind, status, len(pages), msg))
            all_pages.extend(pages)
        except IngestError as e:
            reports.append(FileIngestReport(f.file_id, f.display_name, f.kind, "failed", 0, str(e)))
        except Exception as e:
            # Log only the error TYPE, never file content (confidential).
            log.warning("unexpected ingest error kind=%s type=%s", f.kind, type(e).__name__)
            reports.append(FileIngestReport(f.file_id, f.display_name, f.kind, "failed", 0,
                                            "Unexpected problem reading this file; it was skipped."))
    session.pages = all_pages
    return reports
