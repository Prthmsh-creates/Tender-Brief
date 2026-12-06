"""OCR fallback for scanned pages and images.

Why OCR at all, when a vision LLM can read images? Two reasons:
1. The evidence check needs REAL text to confirm that a quoted snippet exists.
2. It gives us a text version for search/filtering in the UI.
The vision model still receives the (rotated-upright) image as the main source.
"""
import io

from PIL import Image

from app.ingest.image_utils import to_png_bytes


def _confidence_score(pytesseract, img: Image.Image) -> float:
    """Sum of word confidences. Upright text yields many confident words;
    sideways text yields few, low-confidence ones."""
    data = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT)
    score = 0.0
    for text, conf in zip(data["text"], data["conf"]):
        try:
            conf = float(conf)
        except (TypeError, ValueError):
            continue
        if text.strip() and conf > 0:
            score += conf
    return score


def _straighten(pytesseract, img: Image.Image) -> Image.Image:
    """Step 1: ask Tesseract's orientation detector (fast, needs enough text).
    Step 2: if it refuses (sparse page, drawing title block), try the four
    rotations and keep the one that reads best."""
    try:
        osd = pytesseract.image_to_osd(img, output_type=pytesseract.Output.DICT)
        angle = int(osd.get("rotate", 0))
        # OSD reports clockwise degrees needed; PIL rotates counter-clockwise.
        return img.rotate(-angle, expand=True) if angle else img
    except Exception:
        pass

    best_img, best_score = img, -1.0
    for angle in (0, 90, 180, 270):
        candidate = img.rotate(angle, expand=True) if angle else img
        try:
            score = _confidence_score(pytesseract, candidate)
        except Exception:
            continue
        if score > best_score:
            best_img, best_score = candidate, score
    return best_img


def upright_and_ocr(png: bytes):
    """Return (upright_png, text). Never raises: OCR is best-effort."""
    try:
        import pytesseract
    except ImportError:
        return png, ""

    img = Image.open(io.BytesIO(png))
    try:
        img = _straighten(pytesseract, img)
        text = pytesseract.image_to_string(img).strip()
    except Exception:  # Tesseract program not installed, or OCR crashed
        return png, ""
    return to_png_bytes(img), text
