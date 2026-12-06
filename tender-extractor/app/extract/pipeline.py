"""Runs the whole extraction in a fixed, readable order:

  1 read scans/drawings -> 2 build context -> 3 map the pack (roles, amendments)
  -> 4 discover pumps -> 5 details per pump -> 6 conditions -> 7 conflict review
  -> 8 code checks (units, evidence, sanity, missing data) -> final schema validation

Why several small AI calls instead of one giant one? Each answer stays short (no cut-off
JSON), each task has one clear job, and a failure in one step does not destroy the rest.
"""
import json
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from functools import partial

from app.config import get_concurrency
from app.extract import prompts as P
from app.extract.context_builder import ContextTooLarge, build_context, transcribe_image_pages
from app.extract.llm_client import LLMError
from app.schema.llm_outputs import (ConditionList, ConflictList, PackMap, PumpDetail, PumpDiscovery)
from app.schema.models import SCHEMA_VERSION, TenderResult
from app.schema.parameter_catalogue import GROUP_BY_KEY, PARAMETER_CATALOGUE
from app.verify.grouping import dedupe_conditions, find_common_requirements
from app.verify.evidence_check import alnum, verify_all
from app.verify.missing_data import LABELS, compute_missing, ensure_core_parameters
from app.verify.sanity_rules import sanity_check
from app.verify.units import standardise

log = logging.getLogger("tender.pipeline")
KNOWN_KEYS = {p["key"] for p in PARAMETER_CATALOGUE}

CONDITION_GROUPS = [
    ("Bidding: eligibility, documents, deadlines, deposits and fees",
     ["eligibility", "documents", "deadline", "deposit_fee"]),
    ("Contract: penalties, payment, contract terms, site and delivery, legal, other",
     ["penalty", "payment", "contract_terms", "site_delivery", "legal", "other"]),
]


# ---------- small converters: AI objects -> plain dicts ----------
def _evs(items):
    return [{"file_id": e.file_id, "file_name": "", "locator": e.locator, "clause": e.clause,
             "snippet": e.snippet, "verified": False, "match": "exact"} for e in items]


def _param(p):
    # The catalogue label is used for known keys so every tender shows the same wording;
    # the AI's own wording is only kept for unknown keys.
    return {"key": p.key, "label": LABELS.get(p.key) or p.label or p.key, "group": GROUP_BY_KEY.get(p.key),
            "value": p.value, "value_max": p.value_max,
            "value_text": p.value_text, "unit": p.unit, "status": p.status, "qualifier": p.qualifier, "note": p.note,
            "value_std": None, "value_max_std": None, "unit_std": None, "checks": [], "evidence": _evs(p.evidence)}


def _pump(i, d):
    has_qty = d.quantity_value is not None
    return {"pump_id": f"p{i}", "pump_type": d.pump_type, "tags": d.tags, "data_sheet_ref": d.data_sheet_ref,
            "application": d.application,
            "quantity": {"value": d.quantity_value, "unit": d.quantity_unit,
                         "status": "stated" if has_qty else "not_stated", "evidence": _evs(d.evidence)},
            "parameters": [], "special_requirements": []}


def _move_unknown_keys(pump: dict) -> None:
    """Keys outside the catalogue would make database columns inconsistent, so they become
    free-text special requirements instead (nothing is lost)."""
    kept = []
    for p in pump["parameters"]:
        if p["key"] in KNOWN_KEYS:
            kept.append(p)
            continue
        if p["status"] == "not_stated":
            continue
        shown = " ".join(str(x) for x in (p["value"] if p["value"] is not None else p["value_text"], p["unit"]) if x)
        pump["special_requirements"].append({"text": f'{p["label"] or p["key"]}: {shown}'.strip(": "),
                                             "category": "other", "common": False, "evidence": p["evidence"]})
    pump["parameters"] = kept


def _summary_for_review(pumps) -> str:
    lines = []
    for p in pumps:
        q = p["quantity"]
        params = "; ".join(f'{x["key"]}={x["value"] if x["value"] is not None else x["value_text"]} {x["unit"] or ""}'.strip()
                           for x in p["parameters"] if x["status"] != "not_stated")
        lines.append(f'{p["pump_id"]} {p["pump_type"]} qty={q["value"]} {q["unit"]}: {params}')
    return "\n".join(lines) or "(no pumps found)"


def run_extraction(session, llm, reports=None, progress=None) -> dict:
    warnings = []
    tick = progress or (lambda stage, pct: None)
    workers = get_concurrency()

    def attempt(label, fn, fallback):
        try:
            return fn()
        except LLMError as e:
            warnings.append(f"{label} failed: {e}")
            return fallback

    # 1-2 ----------------------------------------------------------------
    tick("Reading scanned pages and drawings", 4)
    transcribe_image_pages(session.pages, llm, warnings, workers=workers,
                           on_progress=lambda d, t: tick(f"Reading scanned pages and drawings ({d} of {t})", 4 + int(9 * d / max(t, 1))))
    file_stats = {}
    for pg in session.pages:
        st = file_stats.setdefault(pg.file_id, {"pages": 0, "ai_read_pages": 0, "unread_pages": 0})
        st["pages"] += 1
        st["ai_read_pages"] += pg.text_source == "vision"
        st["unread_pages"] += not pg.text.strip()
    try:
        context = build_context(session.pages)
    except ContextTooLarge as e:
        raise LLMError(str(e))
    file_list = "\n".join(f"{f.file_id}: {f.display_name}" for f in session.files.values())

    # 3 ------------------------------------------------------------------
    tick("Mapping the tender pack (amendments, superseded files)", 14)
    pack = attempt("Pack mapping", lambda: llm.generate(
        "pack_map", P.SYSTEM_RULES, P.pack_map_prompt(context, file_list), PackMap), PackMap())
    roles = {r.file_id: r.role for r in pack.file_roles}
    pack_json = json.dumps({"file_roles": roles, "amendments": [a.model_dump() for a in pack.amendments]},
                           ensure_ascii=False)

    # 4-6 ----------------------------------------------------------------
    # Speed: the AI calls below are independent, so they run in parallel instead of one after another.
    # The two condition calls start immediately and run while the pumps are being discovered.
    tick("Finding the pumps and conditions", 22)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        cond_futs = [pool.submit(attempt, f"Conditions ({title.split(':')[0]})", partial(
            llm.generate, "conditions", P.SYSTEM_RULES, P.conditions_prompt(context, pack_json, title, cats), ConditionList),
            ConditionList()) for title, cats in CONDITION_GROUPS]
        disc = attempt("Pump discovery", lambda: llm.generate(
            "discover_pumps", P.SYSTEM_RULES, P.discover_pumps_prompt(context, pack_json), PumpDiscovery), PumpDiscovery())
        pumps = [_pump(i, d) for i, d in enumerate(disc.pumps, start=1)]
        detail_futs = {pool.submit(attempt, f"Specifications for {pump['pump_type']}", partial(
            llm.generate, "pump_detail", P.SYSTEM_RULES, P.pump_detail_prompt(context, pack_json, pump), PumpDetail),
            PumpDetail()): pump for pump in pumps}
        total, done = len(detail_futs) + len(cond_futs), 0
        for fut in as_completed(list(detail_futs) + cond_futs):
            done += 1
            tick(f"Reading specifications and conditions ({done} of {total} done)", 28 + int(60 * done / total))
            pump = detail_futs.get(fut)
            if pump is not None:                      # results are applied here, in one thread, so there are no races
                detail = fut.result()
                pump["parameters"] = [_param(p) for p in detail.parameters]
                pump["special_requirements"] = [{"text": s.text, "category": s.category, "common": False,
                                                 "evidence": _evs(s.evidence)} for s in detail.special_requirements]
                _move_unknown_keys(pump)
    conditions, seen = [], set()
    for fut in cond_futs:
        for c in fut.result().conditions:
            key = (c.category, alnum(c.title))
            if key in seen:
                continue
            seen.add(key)
            conditions.append({"condition_id": f"c{len(conditions) + 1}", "category": c.category, "title": c.title,
                               "summary": c.summary, "severity": c.severity, "severity_reason": c.severity_reason,
                               "critical_type": c.critical_type if c.severity == "CRITICAL" else None,
                               "value": c.value, "unit": c.unit, "value_text": c.value_text, "evidence": _evs(c.evidence)})

    # 7 ------------------------------------------------------------------
    tick("Looking for conflicts between documents", 90)
    review = attempt("Conflict review", lambda: llm.generate(
        "conflicts", P.SYSTEM_RULES, P.conflicts_prompt(context, pack_json, _summary_for_review(pumps)), ConflictList),
        ConflictList())
    conflicts = [{"kind": c.kind, "description": c.description, "evidence": _evs(c.evidence)} for c in review.conflicts]
    for a in pack.amendments:           # amendments found in step 3 are shown on the Conflicts radar
        if a.kind == "amendment":
            change = f"{a.old_value} -> {a.new_value}" if a.old_value or a.new_value else ""
            conflicts.append({"kind": "corrigendum_change", "description": f"{a.what_changed} {change}".strip(),
                              "evidence": _evs(a.evidence)})
        elif a.kind == "superseded_document":
            conflicts.append({"kind": "superseded_source", "description": a.what_changed, "evidence": _evs(a.evidence)})
        elif not any("precedence" in c["title"].lower() for c in conditions):
            # A precedence rule is also a contract condition worth showing (once only).
            conditions.append({"condition_id": f"c{len(conditions) + 1}", "category": "contract_terms",
                               "title": "Order of precedence between documents", "summary": a.what_changed,
                               "severity": "ROUTINE", "severity_reason": "Decides which document wins when they disagree.",
                               "critical_type": None, "value": None, "unit": None, "value_text": None, "evidence": _evs(a.evidence)})

    # 8 code checks ---------------------------------------------------------
    tick("Checking every value against the documents", 95)
    conditions = dedupe_conditions(conditions)         # one entry per clause, even if listed twice
    result = {
        "schema_version": SCHEMA_VERSION,
        "tender": {"title": pack.title, "issuer": pack.issuer, "tender_number": pack.tender_number},
        "files": [{"file_id": f.file_id, "name": f.display_name, "role": roles.get(f.file_id, "other"),
                   "status": getattr(reports.get(f.file_id), "status", "ok") if reports else "ok",
                   "message": getattr(reports.get(f.file_id), "message", "") if reports else "",
                   **file_stats.get(f.file_id, {"pages": 0, "ai_read_pages": 0, "unread_pages": 0})}
                  for f in session.files.values()],
        "pumps": pumps,
        "non_pump_items": [{"name": n.name, "quantity_text": n.quantity_text, "evidence": _evs(n.evidence)}
                           for n in disc.non_pump_items],
        "excluded_items": [{"name": x.name, "reason": x.reason, "evidence": _evs(x.evidence)} for x in disc.excluded],
        "common_requirements": [], "conditions": conditions, "conflicts": conflicts, "missing_data": [],
        "warnings": warnings,
    }
    for pump in pumps:
        for p in pump["parameters"]:
            standardise(p)
    result["common_requirements"] = find_common_requirements(pumps)   # clauses shared by many pumps
    verify_all(result, session.pages)                  # evidence + number-in-quote checks
    for pump in pumps:
        result["conflicts"].extend(sanity_check(pump))
        ensure_core_parameters(pump)
    result["missing_data"] = compute_missing(result)
    tick("Done", 100)
    return TenderResult.model_validate(result).model_dump()   # final guarantee: output matches the schema
