"""Plausibility checks on STANDARDISED values. These catch typos and unrealistic tender
values (e.g. suction lift of 40 m) so they are shown to the user instead of passed on silently.
Ranges are deliberately wide: we flag the clearly impossible, not the merely unusual."""
from app.verify.units import DIMENSION

RANGES = {  # key: (min, max, unit shown in the message)
    "flow_rate": (0.01, 200000, "m3/h"), "total_head": (0.5, 2500, "m"),
    "design_pressure": (0.1, 1000, "bar"), "npsh_available": (0.1, 100, "m"),
    "suction_lift": (0, 10, "m"), "motor_power": (0.05, 20000, "kW"),
    "pump_speed": (100, 6000, "rpm"), "motor_speed": (100, 6000, "rpm"),
    "voltage": (24, 15000, "V"), "frequency": (45, 65, "Hz"),
    "fluid_temperature": (-30, 250, "degC"), "ambient_temperature": (-60, 70, "degC"),
    "ph": (0, 14, ""), "min_efficiency": (0, 100, "%"), "site_altitude": (-500, 6000, "m"),
    "max_solid_size": (0, 500, "mm"), "specific_gravity": (0.5, 3, ""),
}


def _checkable(p: dict):
    if p["status"] == "not_stated" or (p.get("value") is None and p.get("value_max") is None):
        return None, None
    if p["key"] in DIMENSION:
        return p.get("value_std"), p.get("value_max_std")   # None when the unit was unclear
    return p.get("value"), p.get("value_max")


def sanity_check(pump: dict) -> list:
    """Returns conflict dicts and adds an 'out_of_range' check to the offending parameter."""
    conflicts = []
    for p in pump["parameters"]:
        rule = RANGES.get(p["key"])
        lo_val, hi_val = _checkable(p)
        if rule is None or (lo_val is None and hi_val is None):
            continue
        lo, hi, unit = rule
        values = []
        for i, v in enumerate((lo_val, hi_val)):
            if v is None:
                continue
            if i == 0 and v == 0 and hi_val is not None:
                continue            # a range may legitimately start at zero (e.g. dosing 0-315 LPH)
            values.append(v)
        bad = [v for v in values if not (lo <= v <= hi)]
        if bad:
            p["checks"].append("out_of_range")
            conflicts.append({
                "kind": "unrealistic_value",
                "description": f"{pump['pump_type']}: {p['label'] or p['key']} = "
                               f"{bad[0]:g} {unit} is outside the plausible range {lo:g} to {hi:g} {unit}. Please check.",
                "evidence": [dict(e) for e in p["evidence"]],
            })
    return conflicts
