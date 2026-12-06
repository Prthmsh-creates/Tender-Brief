"""PDF -> Page list. Handles digital text first, falls back to OCR for scans."""
from app.config import LIMITS
from app.ingest.image_utils import downscale, to_png_bytes
from app.ingest.ocr import upright_and_ocr
from app.ingest.page_model import IngestError, Page


def _table_rows(page) -> str:
    """Tender data sheets are tables. Plain text flattens them into a confusing stream,
    so we ALSO emit tables row by row ('a | b | c'), which keeps value and unit together."""
    try:
        found = page.find_tables()
    except Exception:
        return ""
    rows = []
    for table in found.tables:
        for row in table.extract():
            cells = [(c or "").replace("\n", " ").strip() for c in row]
            if any(cells):
                rows.append(" | ".join(cells))
    return "\n".join(rows)


def _image_coverage(pg) -> float:
    """Share of the page covered by images. A scan is one big picture."""
    try:
        area = abs(pg.rect.width * pg.rect.height) or 1.0
        return sum(abs((i["bbox"][2] - i["bbox"][0]) * (i["bbox"][3] - i["bbox"][1])) for i in pg.get_image_info()) / area
    except Exception:
        return 0.0


def read_pdf(file_id: str, file_name: str, data: bytes):
    import fitz  # PyMuPDF; imported here so other readers work without it

    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception:
        raise IngestError("The PDF is corrupted and could not be opened.")

    pages = []
    with doc:
        if doc.needs_pass:
            raise IngestError("The PDF is password-protected. Please upload an unlocked copy.")
        if doc.page_count == 0:
            raise IngestError("The PDF has no pages.")
        if doc.page_count > LIMITS.max_pdf_pages:
            raise IngestError(f"The PDF has more than {LIMITS.max_pdf_pages} pages, which is over the limit.")

        for i in range(doc.page_count):
            pg = doc[i]
            text = pg.get_text("text", sort=True).strip()
            page = Page(file_id, file_name, "pdf", f"p. {i + 1}", page_no=i + 1)

            # A page is "scanned" when it has almost no text, OR a big picture with only a thin text layer
            # (some scanners add a few junk characters that would otherwise make us trust it).
            scanned = len(text) < LIMITS.min_text_chars_per_page or (len(text) < 300 and _image_coverage(pg) >= 0.6)
            if not scanned:
                tables = _table_rows(pg)
                page.text = text + (f"\n[TABLE ROWS]\n{tables}" if tables else "")
            else:
                # Scanned page: no usable text layer, so render it and OCR it.
                pix = pg.get_pixmap(dpi=LIMITS.render_dpi)
                from PIL import Image
                import io
                img = downscale(Image.open(io.BytesIO(pix.tobytes("png"))))
                upright, ocr_text = upright_and_ocr(to_png_bytes(img))
                page.image_png = upright
                # Basic OCR is often wrong on real scans, so it is NOT trusted as the page text. The AI reads the
                # image instead (see context_builder). OCR text is kept only as a last-resort fallback.
                page.ocr_fallback = ocr_text or text
                page.text, page.text_source = "", "none"
            pages.append(page)
    return pages
