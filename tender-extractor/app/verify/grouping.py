"""Tidying step done in plain code: merge duplicate conditions and find clauses that apply
to many pumps. Why code and not AI? It is deterministic, instant, free, and easy to explain."""
import math
import re

from app.verify.evidence_check import alnum

_STOP = {"for", "of", "and", "the", "to", "in", "a", "an", "on", "by", "or", "with", "at", "as", "per", "all"}
_WORD = re.compile(r"[^\W_]+")


def words(text: str) -> set:
    out = set()
    for w in _WORD.findall((text or "").lower()):
        if w in _STOP:
            continue
        out.add(w[:-1] if len(w) > 3 and w.endswith("s") else w)   # bids -> bid
    return out


def jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


# ---------------- conditions ----------------
def _same_condition(a: dict, b: dict) -> bool:
    j = jaccard(words(a["title"]), words(b["title"]))
    same_value = a.get("value") is not None and a.get("value") == b.get("value") and a.get("unit") == b.get("unit")
    # Same wording, OR a similar title carrying the same number (e.g. "Performance Security" 5% twice).
    return j >= 0.6 or (same_value and j >= 0.34)


def _merge_evidence(into: list, extra: list) -> None:
    seen = {alnum(e["snippet"]) for e in into}
    for e in extra:
        if alnum(e["snippet"]) not in seen:
            into.append(e)
            seen.add(alnum(e["snippet"]))


def dedupe_conditions(conditions: list) -> list:
    """The AI sometimes lists one clause under two categories. Keep one entry, keep the
    stricter severity, and keep all evidence. IDs are renumbered afterwards."""
    merged = []
    for c in conditions:
        twin = next((m for m in merged if _same_condition(m, c)), None)
        if twin is None:
            merged.append(c)
            continue
        if c["severity"] == "CRITICAL" and twin["severity"] != "CRITICAL":
            twin["severity"], twin["severity_reason"] = "CRITICAL", c["severity_reason"]
            twin["critical_type"] = c.get("critical_type")
        for field in ("value", "unit", "value_text"):
            if twin.get(field) is None and c.get(field) is not None:
                twin[field] = c[field]
        _merge_evidence(twin["evidence"], c["evidence"])
    for i, c in enumerate(merged, start=1):
        c["condition_id"] = f"c{i}"
    return merged


# ---------------- clauses shared by several pumps ----------------
def find_common_requirements(pumps: list, min_similarity: float = 0.7) -> list:
    """If (almost) the same special requirement appears for many pumps (noise limits,
    standard tests...), show it once. Sets requirement['common'] and returns the shared list."""
    n = len(pumps)
    if n < 3:
        return []
    threshold = max(3, math.ceil(0.4 * n))
    items = [(pi, ri, words(r["text"])) for pi, p in enumerate(pumps) for ri, r in enumerate(p["special_requirements"])]
    taken, common = set(), []
    for pi, ri, wset in items:
        if (pi, ri) in taken:
            continue
        members = {pi: (pi, ri)}
        for pj, rj, wj in items:
            if pj != pi and pj not in members and (pj, rj) not in taken and jaccard(wset, wj) >= min_similarity:
                members[pj] = (pj, rj)
        if len(members) < threshold:
            continue
        for key in members.values():
            taken.add(key)
            pumps[key[0]]["special_requirements"][key[1]]["common"] = True
        first = pumps[pi]["special_requirements"][ri]
        common.append({"text": first["text"], "category": first.get("category", "other"),
                       "pump_ids": [pumps[k]["pump_id"] for k in sorted(members)],
                       "evidence": [dict(e) for e in first["evidence"]]})
    return common
