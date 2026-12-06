"""Strict upload validation. Runs BEFORE any parser touches the bytes.

Defence in depth: we do not trust the file name, the extension, or the
browser-supplied MIME type. The real test is the file's own magic bytes.
"""
import io
import uuid
import zipfile
from dataclasses import dataclass

from app.config import LIMITS, Limits


class UploadRejected(Exception):
    """Raised with a plain-English reason that is safe to show the user."""


EXT_TO_KIND = {".pdf": "pdf", ".xlsx": "xlsx", ".png": "png", ".jpg": "jpg", ".jpeg": "jpg"}

MAGIC = {
    "pdf": b"%PDF-",
    "png": b"\x89PNG\r\n\x1a\n",
    "jpg": b"\xff\xd8\xff",
    "xlsx": b"PK\x03\x04",  # xlsx is a zip container
}
OLE_MAGIC = b"\xd0\xcf\x11\xe0"  # old .xls files AND password-protected .xlsx

MIME_OK = {
    "pdf": {"application/pdf"},
    "xlsx": {"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"},
    "png": {"image/png"},
    "jpg": {"image/jpeg"},
}
# Some browsers/OSes send no type or a generic one. Magic bytes still decide.
GENERIC_MIME = {"", "application/octet-stream"}


@dataclass
class ValidatedUpload:
    file_id: str
    display_name: str
    kind: str
    data: bytes


def safe_display_name(raw: str) -> str:
    """Keep only the last path part and printable characters.

    The name is for DISPLAY only. We never use it as a path on disk; storage
    uses a random file_id, so "../../x" cannot escape anything.
    """
    name = (raw or "").replace("\\", "/").split("/")[-1]
    name = "".join(ch for ch in name if ch.isprintable() and ch not in '<>:"|?*')
    name = name.strip(" .")
    return name[:120] or "unnamed"


def _extension(name: str) -> str:
    return ("." + name.rsplit(".", 1)[-1].lower()) if "." in name else ""


def _check_xlsx_zip(data: bytes, limits: Limits) -> None:
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise UploadRejected("The Excel file is corrupted.")
    infos = zf.infolist()
    if len(infos) > limits.max_xlsx_entries:
        raise UploadRejected("The Excel file contains too many internal parts.")
    uncompressed = sum(i.file_size for i in infos)
    compressed = max(sum(i.compress_size for i in infos), 1)
    # Zip bomb = tiny file that expands to gigabytes. We only read sizes, never extract.
    if uncompressed > limits.max_xlsx_uncompressed or uncompressed / compressed > limits.max_xlsx_ratio:
        raise UploadRejected("The Excel file expands to an unsafe size and was rejected.")
    names = {i.filename for i in infos}
    if "xl/workbook.xml" not in names:
        raise UploadRejected("This does not look like a valid .xlsx workbook.")
    if any(n.lower().endswith("vbaproject.bin") for n in names):
        raise UploadRejected("Excel files with macros are not accepted.")


def _check_image(data: bytes, limits: Limits) -> None:
    from PIL import Image  # imported lazily so non-image uploads do not need it

    try:
        with Image.open(io.BytesIO(data)) as img:  # reads the header only
            w, h = img.size
    except Exception:
        raise UploadRejected("The image is corrupted or unreadable.")
    if w * h > limits.max_image_pixels:
        raise UploadRejected("The image is too large (pixel count) and was rejected.")


def validate_upload(name: str, mime: str, data: bytes, limits: Limits = LIMITS) -> ValidatedUpload:
    display = safe_display_name(name)
    kind = EXT_TO_KIND.get(_extension(display))
    if kind is None:
        raise UploadRejected(f"'{display}': only PDF, XLSX, PNG and JPG files are accepted.")
    if len(data) == 0:
        raise UploadRejected(f"'{display}' is empty.")
    if len(data) > limits.max_file_bytes:
        raise UploadRejected(f"'{display}' is larger than {limits.max_file_bytes // (1024 * 1024)} MB.")

    mime = (mime or "").split(";")[0].strip().lower()
    if mime not in GENERIC_MIME and mime not in MIME_OK[kind]:
        raise UploadRejected(f"'{display}': file type does not match its extension.")

    head = data[:1024]
    if kind == "xlsx" and head.startswith(OLE_MAGIC):
        raise UploadRejected(f"'{display}' is password-protected or an old Excel format. Save it as a normal .xlsx.")
    # PDF spec allows a little junk before the header, so we search the first 1 KB.
    ok = (MAGIC[kind] in head) if kind == "pdf" else head.startswith(MAGIC[kind])
    if not ok:
        raise UploadRejected(f"'{display}': content does not match a {kind.upper()} file.")

    if kind == "xlsx":
        _check_xlsx_zip(data, limits)
    elif kind in ("png", "jpg"):
        _check_image(data, limits)

    return ValidatedUpload(uuid.uuid4().hex[:8], display, kind, data)


def validate_pack(items, limits: Limits = LIMITS):
    """items: iterable of (name, mime, bytes). Returns (accepted, rejected).

    One bad file must not sink the whole pack, so problems are collected per file.
    """
    accepted, rejected, total = [], [], 0
    for name, mime, data in items:
        shown = safe_display_name(name)
        if len(accepted) >= limits.max_files:
            rejected.append({"name": shown, "reason": f"Limit of {limits.max_files} files per pack reached."})
            continue
        if total + len(data) > limits.max_total_bytes:
            rejected.append({"name": shown, "reason": "Total upload size limit reached."})
            continue
        try:
            ok = validate_upload(name, mime, data, limits)
        except UploadRejected as e:
            rejected.append({"name": shown, "reason": str(e)})
            continue
        total += len(data)
        accepted.append(ok)
    return accepted, rejected
