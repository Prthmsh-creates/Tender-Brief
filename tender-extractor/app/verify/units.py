"""Deterministic unit standardisation (code, not AI).

Why in code? Arithmetic by an AI model is unreliable, and a database needs ONE
unit per quantity to compare tenders (250 LPS and 900 m3/h are the same flow).
We keep the tender's own value+unit untouched and ADD value_std/unit_std.
"""
import re

# Which physical quantity each catalogue key measures. Keys not listed here
# (ph, specific_gravity...) are dimensionless or text and need no conversion.
DIMENSION = {
    "flow_rate": "flow", "total_head": "head", "suction_lift": "head", "npsh_available": "head",
    "design_pressure": "pressure", "motor_power": "power",
    "pump_speed": "rpm", "motor_speed": "rpm",
    "fluid_temperature": "temp", "ambient_temperature": "temp",
    "voltage": "volt", "frequency": "hz",
    "max_solid_size": "len_mm", "site_altitude": "len_m", "min_efficiency": "pct",
}
STD_UNIT = {"flow": "m3/h", "head": "m", "pressure": "bar", "power": "kW", "rpm": "rpm", "temp": "degC",
            "volt": "V", "hz": "Hz", "len_mm": "mm", "len_m": "m", "pct": "%"}

# factor = how many STANDARD units one of this unit equals
FACTORS = {
    "flow": {"m3/h": 1, "cum/h": 1, "cmh": 1, "m3/s": 3600, "cumec": 3600, "l/s": 3.6, "lps": 3.6,
             "ltr/s": 3.6, "lpm": 0.06, "l/min": 0.06, "lph": 0.001, "l/h": 0.001, "ltr/h": 0.001,
             "m3/day": 1 / 24, "mld": 1000 / 24, "gpm": 0.227125},
    "head": {"m": 1, "mtr": 1, "meter": 1, "metre": 1, "mwc": 1, "mlc": 1, "mwg": 1, "ft": 0.3048},
    "pressure": {"bar": 1, "kg/cm2": 0.980665, "kgf/cm2": 0.980665, "kg/sqcm": 0.980665,
                 "kpa": 0.01, "mpa": 10, "psi": 0.0689476, "atm": 1.01325},
    "power": {"kw": 1, "w": 0.001, "hp": 0.7457, "bhp": 0.7457, "mw": 1000},
    "rpm": {"rpm": 1, "r/min": 1, "rev/min": 1},
    "volt": {"v": 1, "kv": 1000},
    "hz": {"hz": 1},
    "len_mm": {"mm": 1, "cm": 10, "m": 1000, "in": 25.4},
    "len_m": {"m": 1, "mtr": 1, "ft": 0.3048, "km": 1000, "mm": 0.001},
    "pct": {"%": 1, "percent": 1},
}
CELSIUS = {"°c", "degc", "c", "℃"}
FAHRENHEIT = {"°f", "degf", "f", "℉"}


def _norm(unit: str) -> str:
    u = re.sub(r"\(.*?\)", "", unit.lower()).strip()   # "kg/cm2 (g)" -> "kg/cm2"
    for a, b in (("³", "3"), ("²", "2"), ("·", ""), (" ", ""), (".", ""), ("sec", "s"), ("hr", "h"), ("per", "/")):
        u = u.replace(a, b)
    return u


def _convert(dim: str, value: float, unit: str):
    u = _norm(unit)
    if dim == "temp":
        if u in CELSIUS:
            return value
        if u in FAHRENHEIT:
            return (value - 32) * 5 / 9
        return None
    factor = FACTORS[dim].get(u)
    return None if factor is None else value * factor


def standardise(param: dict) -> None:
    """Fill value_std / value_max_std / unit_std in place. Unknown units are flagged, never guessed."""
    dim = DIMENSION.get(param["key"])
    if dim is None or param.get("status") == "not_stated":
        return
    value, vmax = param.get("value"), param.get("value_max")
    if value is None and vmax is None:
        return
    unit = param.get("unit")
    if not unit:
        param["checks"].append("unit_unclear")
        return
    if value is not None:
        std = _convert(dim, value, unit)
        if std is None:
            param["checks"].append("unit_unclear")
            return
        param["value_std"] = round(std, 6)
    if vmax is not None:
        mx = _convert(dim, vmax, unit)
        if mx is None:
            param["checks"].append("unit_unclear")
            return
        param["value_max_std"] = round(mx, 6)
    param["unit_std"] = STD_UNIT[dim]
