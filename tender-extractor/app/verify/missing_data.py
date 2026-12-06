"""Makes 'NOT STATED IN TENDER' explicit for the parameters pump selection needs most."""
from app.schema.parameter_catalogue import GROUP_BY_KEY, PARAMETER_CATALOGUE

LABELS = {p["key"]: p["label"] for p in PARAMETER_CATALOGUE}

# Each tuple = alternatives; any ONE stated value satisfies the group
# (a dosing pump gives discharge pressure instead of head, for example).
CORE_GROUPS = [
    ("flow_rate",), ("total_head", "design_pressure"), ("fluid_type",), ("fluid_temperature",),
    ("npsh_available",), ("pump_configuration",), ("motor_power",), ("voltage",), ("frequency",),
    ("material_casing",), ("material_impeller",),
]


def _has_value(p: dict) -> bool:
    return p["status"] != "not_stated" and (p.get("value") is not None or bool(p.get("value_text")))


def ensure_core_parameters(pump: dict) -> None:
    by_key = {}
    for p in pump["parameters"]:
        by_key.setdefault(p["key"], []).append(p)
    for group in CORE_GROUPS:
        if any(_has_value(p) for k in group for p in by_key.get(k, [])):
            continue
        if group[0] in by_key:           # the AI already reported it as not_stated
            continue
        pump["parameters"].append({
            "key": group[0], "label": LABELS.get(group[0], group[0]), "group": GROUP_BY_KEY.get(group[0]), "value": None, "value_max": None,
            "value_text": None, "unit": None, "status": "not_stated", "qualifier": None,
            "note": "Not found anywhere in the uploaded documents.",
            "value_std": None, "value_max_std": None, "unit_std": None, "checks": [], "evidence": [],
        })


def compute_missing(result: dict) -> list:
    out = []
    for pump in result["pumps"]:
        for p in pump["parameters"]:
            if p["status"] == "not_stated":
                out.append({"pump_id": pump["pump_id"], "key": p["key"], "label": p["label"] or p["key"]})
    return out
