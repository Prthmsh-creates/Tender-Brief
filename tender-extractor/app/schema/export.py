"""Turns the result dict into downloadable files. Pure functions: easy to test and explain.

Design for databases: CSVs are 'long' tables (one row per parameter / condition / issue) with
the tender number on every row, so files from hundreds of tenders can simply be stacked together.
"""
import csv
import io
import json

# Spreadsheet programs run text starting with these characters as formulas. Tender text is
# untrusted, so we defuse it with a leading apostrophe (CSV injection defence).
_FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r")


def _safe(cell):
    if isinstance(cell, str) and cell and cell[0] in _FORMULA_STARTS:
        return "'" + cell
    return cell


def _csv(header, rows) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\r\n")
    writer.writerow(header)
    for row in rows:
        writer.writerow([_safe(c) for c in row])
    return "\ufeff" + buf.getvalue()          # BOM so Excel on Windows reads UTF-8 correctly


def _source(owner: dict):
    evs = owner.get("evidence") or []
    if not evs:
        return ["", "", "", "", ""]
    e = evs[0]
    return [e.get("file_name", ""), e.get("locator", ""), e.get("clause") or "", e.get("snippet", ""),
            "yes" if e.get("verified") else "no"]


def result_to_json(result: dict) -> str:
    return json.dumps(result, indent=2, ensure_ascii=False)


def pumps_csv(result: dict) -> str:
    t = result["tender"]
    head = ["tender_number", "tender_title", "pump_id", "pump_type", "tags", "quantity", "quantity_unit", "group", "key",
            "label", "qualifier", "status", "value", "value_max", "value_text", "unit", "value_std", "value_max_std",
            "unit_std", "checks", "source_file", "source_location", "clause", "quote", "quote_verified"]
    rows = []
    for p in result["pumps"]:
        base = [t["tender_number"], t["title"], p["pump_id"], p["pump_type"], p["tags"],
                p["quantity"]["value"], p["quantity"]["unit"]]
        for x in p["parameters"]:
            rows.append(base + [x["group"], x["key"], x["label"], x["qualifier"], x["status"], x["value"], x["value_max"],
                                x["value_text"], x["unit"], x["value_std"], x["value_max_std"], x["unit_std"],
                                ";".join(x["checks"])] + _source(x))
        for s in p["special_requirements"]:
            rows.append(base + ["special", "special_requirement", s["category"],
                                "common to several pumps" if s.get("common") else "", "stated", None, None, s["text"],
                                None, None, None, None, ""] + _source(s))
    return _csv(head, rows)


def conditions_csv(result: dict) -> str:
    t = result["tender"]
    head = ["tender_number", "condition_id", "category", "severity", "critical_type", "severity_reason", "title", "summary",
            "value", "unit", "value_text", "source_file", "source_location", "clause", "quote", "quote_verified"]
    rows = [[t["tender_number"], c["condition_id"], c["category"], c["severity"], c.get("critical_type"),
             c["severity_reason"], c["title"], c["summary"], c["value"], c["unit"], c["value_text"]] + _source(c)
            for c in result["conditions"]]
    return _csv(head, rows)


def issues_csv(result: dict) -> str:
    t = result["tender"]
    head = ["tender_number", "type", "pump_id", "description", "source_file", "source_location", "clause", "quote",
            "quote_verified"]
    rows = []
    for c in result["conflicts"]:
        rows.append([t["tender_number"], c["kind"], "", c["description"]] + _source(c))
    for m in result["missing_data"]:
        rows.append([t["tender_number"], "missing_data", m["pump_id"], f'{m["label"]}: NOT STATED IN TENDER', "", "", "", "", ""])
    for x in result["excluded_items"]:
        rows.append([t["tender_number"], "excluded_item", "", f'{x["name"]}: {x["reason"]}'] + _source(x))
    for n in result["non_pump_items"]:
        rows.append([t["tender_number"], "non_pump_equipment", "", n["name"]] + _source(n))
    for w in result["warnings"]:
        rows.append([t["tender_number"], "warning", "", w, "", "", "", "", ""])
    return _csv(head, rows)


EXPORTS = {
    "json": (result_to_json, "application/json", "tender_result.json"),
    "pumps": (pumps_csv, "text/csv; charset=utf-8", "pump_specifications.csv"),
    "conditions": (conditions_csv, "text/csv; charset=utf-8", "bid_conditions.csv"),
    "issues": (issues_csv, "text/csv; charset=utf-8", "issues_and_missing_data.csv"),
}
