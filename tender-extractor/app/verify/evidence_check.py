"""Anti-hallucination check: does every quoted snippet REALLY exist in the documents?

The AI must cite a verbatim snippet for each value. Here, plain code looks that snippet
up in the real page text. Quotes that cannot be found are flagged (never silently trusted),
wrong page labels are repaired, and numbers are checked against their own quote.
"""
import re

MIN_SNIPPET_ALNUM = 8          # shorter quotes are too weak to prove anything
APPROX_MIN_TOKENS = 4          # approximate matching needs a few words to be meaningful
APPROX_THRESHOLD = 0.85
_NUMBER = re.compile(r"\d[\d,]*\.?\d*")
_WORD = re.compile(r"\w+")
WORD_NUMBERS = {"single": 1, "one": 1, "simplex": 1, "double": 2, "two": 2, "twin": 2, "duplex": 2,
                "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}


def alnum(text: str) -> str:
    """Lowercase letters/digits only. Makes matching immune to spacing, table pipes,
    line breaks and punctuation differences between the PDF text and the AI's quote."""
    return "".join(ch for ch in (text or "").lower() if ch.isalnum())


def _tokens(text: str) -> set:
    return set(_WORD.findall((text or "").lower()))


def build_index(pages):
    """{file_id: [(locator, alnum_text, token_set, text_source), ...]}"""
    index = {}
    for p in pages:
        index.setdefault(p.file_id, []).append((p.locator, alnum(p.text), _tokens(p.text), p.text_source))
    return index


def _approx(snippet: str, tokens: set) -> bool:
    """Text read from images (OCR / AI transcription) rarely matches a quote character by
    character, so for those pages we accept a quote whose words are almost all present."""
    snip = _tokens(snippet)
    return len(snip) >= APPROX_MIN_TOKENS and len(snip & tokens) / len(snip) >= APPROX_THRESHOLD


def verify_one(ev: dict, index: dict, names: dict) -> None:
    ev["verified"], ev["match"] = False, "exact"
    ev["file_name"] = names.get(ev.get("file_id"), "unknown file")
    key = alnum(ev.get("snippet", ""))
    if len(key) < MIN_SNIPPET_ALNUM:
        return

    def accept(fid, loc, match="exact"):
        ev.update(file_id=fid, locator=loc, verified=True, match=match, file_name=names.get(fid, "unknown file"))

    cited = index.get(ev.get("file_id"), [])
    # 1) exact: cited file+page, 2) exact: any page of the cited file, 3) exact: any file (AI mistyped the id)
    for loc, text, _, _ in cited:
        if loc == ev.get("locator") and key in text:
            return accept(ev["file_id"], loc)
    for loc, text, _, _ in cited:
        if key in text:
            return accept(ev["file_id"], loc)
    for fid, pgs in index.items():
        for loc, text, _, _ in pgs:
            if key in text:
                return accept(fid, loc)
    # 4) approximate, image-derived pages only
    for fid, pgs in [(ev.get("file_id"), cited)] + list(index.items()):
        for loc, _, tokens, source in pgs:
            if source in ("vision", "ocr") and _approx(ev.get("snippet", ""), tokens):
                return accept(fid, loc, "approximate")


def number_in_text(value: float, text: str) -> bool:
    """Is this number written in the quote? (1250 matches '1,250'; 0.5 matches '0.50';
    1 matches 'single')."""
    for m in _NUMBER.findall((text or "").replace(",", "")):
        try:
            if abs(float(m) - abs(value)) <= 1e-9 * max(1.0, abs(value)):
                return True
        except ValueError:
            continue
    return any(WORD_NUMBERS.get(w) == value for w in _WORD.findall((text or "").lower()))


def evidence_owners(result: dict):
    """Everything in the result that carries an 'evidence' list."""
    for pump in result["pumps"]:
        yield pump["quantity"]
        yield from pump["parameters"]
        yield from pump["special_requirements"]
    for key in ("non_pump_items", "excluded_items", "conditions", "conflicts", "common_requirements"):
        yield from result.get(key, [])


def verify_all(result: dict, pages) -> dict:
    index = build_index(pages)
    names = {f["file_id"]: f["name"] for f in result["files"]}
    total = bad = 0
    for owner in evidence_owners(result):
        for ev in owner["evidence"]:
            verify_one(ev, index, names)
            total += 1
            bad += 0 if ev["verified"] else 1
    for pump in result["pumps"]:
        for p in pump["parameters"]:
            if p["status"] == "not_stated":
                continue
            evs = p["evidence"]
            if not evs:
                p["checks"].append("no_evidence")
            elif not any(e["verified"] for e in evs):
                p["checks"].append("unverified_quote")
            if p.get("value") is not None and evs and not any(number_in_text(p["value"], e["snippet"]) for e in evs):
                p["checks"].append("value_not_in_quote")
    return {"evidence_total": total, "evidence_unverified": bad}
