"""Run with:  python -m unittest discover -s tests -v
Uses only the standard library test runner so it works without pytest."""
import io
import os
import sys
import unittest
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from app.config import Limits
from app.security.session_store import SessionStore, StoredFile
from app.security.validators import UploadRejected, safe_display_name, validate_pack, validate_upload

PDF_BYTES = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n%%EOF"


def make_xlsx() -> bytes:
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "BOQ"
    ws.append(["Item", "Description", "Qty", "Unit"])
    ws.append([1, "Raw water pump", 4.0, "Nos"])
    ws.append([])
    ws.append([2, "Clear water pump", 3, "Nos"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def make_png_with_text(rotate=0) -> bytes:
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new("RGB", (900, 300), "white")
    ImageDraw.Draw(img).text((30, 100), "FLOW 1250 CUBIC METRE PER HOUR", fill="black",
                             font=ImageFont.load_default(size=40))
    if rotate:
        img = img.rotate(rotate, expand=True)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


class ValidatorTests(unittest.TestCase):
    def test_filename_traversal_is_stripped(self):
        self.assertEqual(safe_display_name("../../etc/passwd"), "passwd")
        self.assertEqual(safe_display_name("..\\..\\win.ini"), "win.ini")

    def test_rejects_unknown_extension(self):
        with self.assertRaises(UploadRejected):
            validate_upload("virus.exe", "application/octet-stream", b"MZ....")

    def test_rejects_wrong_content_for_extension(self):
        with self.assertRaises(UploadRejected):
            validate_upload("fake.pdf", "application/pdf", make_png_with_text())

    def test_accepts_pdf_header(self):
        ok = validate_upload("NIT.pdf", "application/pdf", PDF_BYTES)
        self.assertEqual(ok.kind, "pdf")
        self.assertNotIn("NIT", ok.file_id)  # storage id is random, not the name

    def test_rejects_mime_mismatch(self):
        with self.assertRaises(UploadRejected):
            validate_upload("a.pdf", "image/png", PDF_BYTES)

    def test_rejects_oversize(self):
        tiny = Limits(max_file_bytes=10)
        with self.assertRaises(UploadRejected):
            validate_upload("a.pdf", "application/pdf", PDF_BYTES, tiny)

    def test_rejects_password_protected_or_old_excel(self):
        with self.assertRaises(UploadRejected) as cm:
            validate_upload("a.xlsx", "", b"\xd0\xcf\x11\xe0" + b"\x00" * 100)
        self.assertIn("password", str(cm.exception).lower())

    def test_rejects_zip_bomb(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("xl/workbook.xml", b"\x00" * (30 * 1024 * 1024))
        with self.assertRaises(UploadRejected) as cm:
            validate_upload("bomb.xlsx", "", buf.getvalue())
        self.assertIn("unsafe", str(cm.exception).lower())

    def test_accepts_real_xlsx_and_png(self):
        self.assertEqual(validate_upload("b.xlsx", "", make_xlsx()).kind, "xlsx")
        self.assertEqual(validate_upload("d.png", "image/png", make_png_with_text()).kind, "png")

    def test_pack_limit_and_partial_failure(self):
        items = [("a.pdf", "", PDF_BYTES), ("bad.exe", "", b"x"), ("b.pdf", "", PDF_BYTES), ("c.pdf", "", PDF_BYTES)]
        ok, bad = validate_pack(items, Limits(max_files=2))
        self.assertEqual(len(ok), 2)
        self.assertEqual(len(bad), 2)  # the .exe and the one over the limit


class SessionTests(unittest.TestCase):
    def test_purge_wipes_everything(self):
        store = SessionStore()
        s = store.create()
        s.files["f1"] = StoredFile("f1", "a.pdf", "pdf", b"secret")
        self.assertTrue(store.purge(s.session_id))
        self.assertIsNone(store.get(s.session_id))
        self.assertFalse(store.purge(s.session_id))

    def test_expired_sessions_are_purged(self):
        store = SessionStore(ttl_seconds=-1)  # everything is already "expired"
        s = store.create()
        self.assertEqual(store.purge_expired(), 1)
        self.assertIsNone(store.get(s.session_id))


class IngestTests(unittest.TestCase):
    def test_excel_rows_are_chunked_with_row_numbers(self):
        from app.ingest.ingest_pack import ingest_session
        store = SessionStore()
        s = store.create()
        s.files["x"] = StoredFile("x", "boq.xlsx", "xlsx", make_xlsx())
        reports = ingest_session(s)
        self.assertEqual(reports[0].status, "ok")
        text = s.pages[0].text
        self.assertIn("R2: 1 | Raw water pump | 4 | Nos", text)   # 4.0 shown as 4
        self.assertIn("R4: 2 | Clear water pump | 3 | Nos", text)  # blank row 3 skipped
        self.assertEqual(s.pages[0].locator, "Sheet 'BOQ' rows 1-4")

    def test_broken_file_does_not_crash_pack(self):
        from app.ingest.ingest_pack import ingest_session
        store = SessionStore()
        s = store.create()
        s.files["x"] = StoredFile("x", "broken.xlsx", "xlsx", b"PK\x03\x04garbage")
        s.files["y"] = StoredFile("y", "boq.xlsx", "xlsx", make_xlsx())
        reports = {r.file_id: r for r in ingest_session(s)}
        self.assertEqual(reports["x"].status, "failed")
        self.assertEqual(reports["y"].status, "ok")

    def test_rotated_image_is_straightened_and_read(self):
        import shutil
        if not shutil.which("tesseract"):
            self.skipTest("Tesseract not installed")
        from app.ingest.image_reader import read_image
        page = read_image("i", "scan.png", "png", make_png_with_text(rotate=90))[0]
        self.assertEqual(page.text, "")                 # the AI reads images; OCR is only a fallback
        self.assertIn("1250", page.ocr_fallback)
        self.assertIsNotNone(page.image_png)


if __name__ == "__main__":
    unittest.main()
