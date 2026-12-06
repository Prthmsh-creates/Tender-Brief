"""PNG/JPG -> one Page. Images are often drawings, so the image itself is kept
for the vision model; OCR text is added as a searchable, verifiable companion."""
import io

from PIL import Image

from app.ingest.image_utils import downscale, to_png_bytes
from app.ingest.ocr import upright_and_ocr
from app.ingest.page_model import IngestError, Page


def read_image(file_id: str, file_name: str, kind: str, data: bytes):
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except Exception:
        raise IngestError("The image is corrupted or unreadable.")
    img = downscale(img)
    upright, text = upright_and_ocr(to_png_bytes(img))
    # Drawings and photos are read by the AI (see context_builder); OCR text is only a fallback.
    return [Page(file_id, file_name, kind, "image", page_no=1, text="", text_source="none",
                 image_png=upright, ocr_fallback=text)]
