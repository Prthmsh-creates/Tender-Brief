"""Small image helpers shared by the PDF and image readers."""
import io

from PIL import Image

from app.config import LIMITS


def to_png_bytes(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG")
    return buf.getvalue()


def downscale(img: Image.Image, max_side: int = LIMITS.max_image_side) -> Image.Image:
    """Shrink very large images: vision models do not need 8000px scans, and it saves quota."""
    w, h = img.size
    longest = max(w, h)
    if longest <= max_side:
        return img
    scale = max_side / longest
    return img.resize((int(w * scale), int(h * scale)), Image.LANCZOS)
