"""Turns Page objects into the text the AI reads, with safe labels and clean boundaries."""
import re
from concurrent.futures import ThreadPoolExecutor, as_completed

from app.extract.llm_client import LLMError
from app.extract.prompts import TRANSCRIBE_PROMPT, TRANSCRIBE_SYSTEM

MAX_VISION_PAGES = 150           # a fully scanned tender can be long; pages beyond this are skipped
MAX_CONTEXT_CHARS = 2_400_000    # roughly 600k tokens; beyond this a single pass cannot work


class ContextTooLarge(Exception):
    pass


_OUR_TAGS = re.compile(r"</?\s*(tender_documents|pack_map)\s*>", re.I)
_FAKE_LABELS = re.compile(r"(?m)^(\s*)(===|---)")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def sanitize(text: str) -> str:
    """Prompt-injection hygiene: document text must not be able to close our data block
    or imitate our file/page labels, so it can never pose as instructions or fake provenance."""
    text = _CONTROL.sub("", text or "")
    text = _OUR_TAGS.sub("[tag removed]", text)
    return _FAKE_LABELS.sub(r"\1\\\2", text)


def transcribe_image_pages(pages, llm, warnings: list, workers: int = 1, on_progress=None) -> None:
    """Pages with no text (scans, drawings) are read by the vision model so that
    (a) the main extraction can use them and (b) quotes from them can be verified as real text.
    Pages are read in parallel because a scanned tender can have dozens of them.
    Basic OCR text is used only when the AI could not read a page."""
    targets = [pg for pg in pages if pg.image_png and not pg.text.strip()]
    run, skipped = targets[:MAX_VISION_PAGES], targets[MAX_VISION_PAGES:]

    def read(pg):
        try:
            return pg, llm.generate_text(TRANSCRIBE_SYSTEM, TRANSCRIBE_PROMPT, [pg.image_png]).strip(), None
        except LLMError as e:
            return pg, "", str(e)

    results, done = [], 0
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        for fut in as_completed([pool.submit(read, pg) for pg in run]):
            results.append(fut.result())
            done += 1
            if on_progress:
                on_progress(done, len(run))

    for pg, text, error in results + [(pg, "", "too many scanned pages in this pack") for pg in skipped]:
        if len(text) >= 15:
            pg.text, pg.text_source = text, "vision"
        elif pg.ocr_fallback.strip():
            pg.text, pg.text_source = pg.ocr_fallback, "ocr"
            warnings.append(f"{pg.file_name} ({pg.locator}): read with basic OCR only, so details may be missing"
                            + (f" ({error})." if error else "."))
        else:
            warnings.append(f"{pg.file_name} ({pg.locator}): no text could be read from this page"
                            + (f" ({error})." if error else "."))


def build_context(pages) -> str:
    out, seen = ["<tender_documents>"], set()
    for pg in pages:
        if pg.file_id not in seen:
            seen.add(pg.file_id)
            out.append(f"=== FILE {pg.file_id}: {sanitize(pg.file_name)} ({pg.kind}) ===")
        out.append(f"--- [{pg.file_id} | {pg.locator}] ---")
        if pg.text_source == "vision":
            out.append("(text below was produced by AI transcription of an image and may contain reading errors)")
        out.append(sanitize(pg.text) if pg.text.strip() else "(no readable text on this page)")
    out.append("</tender_documents>")
    context = "\n".join(out)
    if len(context) > MAX_CONTEXT_CHARS:
        raise ContextTooLarge("This tender pack is too large to analyse in one pass.")
    return context
