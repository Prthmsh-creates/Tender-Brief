"""The fixed list of pump parameters we ask the extractor to look for.

Why a fixed catalogue? When hundreds of tenders go into one database, the same
thing must always have the same key ("flow_rate", never "discharge" in one row and
"capacity" in another). The LLM maps the tender's own wording onto these keys.
Anything that does NOT fit goes into `special_requirements` instead.

'kind' tells the UI/validator what a value looks like: number, range or text.
"""

PARAMETER_CATALOGUE = [
    # --- hydraulic duty (what pump selection software needs most) ---
    {"key": "flow_rate", "label": "Flow rate / discharge", "kind": "number", "unit_hint": "m3/h"},
    {"key": "total_head", "label": "Total head (TDH)", "kind": "number", "unit_hint": "m"},
    {"key": "design_pressure", "label": "Design / discharge pressure", "kind": "number", "unit_hint": "bar"},
    {"key": "npsh_available", "label": "NPSH available", "kind": "number", "unit_hint": "m"},
    {"key": "suction_condition", "label": "Suction condition (flooded / lift)", "kind": "text", "unit_hint": None},
    {"key": "suction_lift", "label": "Suction lift", "kind": "number", "unit_hint": "m"},
    {"key": "pump_speed", "label": "Pump speed", "kind": "number", "unit_hint": "rpm"},
    {"key": "operating_hours", "label": "Operating hours", "kind": "number", "unit_hint": "h/day"},
    # --- fluid ---
    {"key": "fluid_type", "label": "Fluid / liquid handled", "kind": "text", "unit_hint": None},
    {"key": "fluid_temperature", "label": "Fluid temperature", "kind": "number", "unit_hint": "degC"},
    {"key": "specific_gravity", "label": "Specific gravity / density", "kind": "number", "unit_hint": None},
    {"key": "viscosity", "label": "Viscosity", "kind": "number", "unit_hint": "cP"},
    {"key": "ph", "label": "pH", "kind": "number", "unit_hint": None},
    {"key": "solids_content", "label": "Suspended solids / TSS", "kind": "number", "unit_hint": "mg/L"},
    {"key": "max_solid_size", "label": "Maximum solid size", "kind": "number", "unit_hint": "mm"},
    {"key": "chloride_content", "label": "Chlorides", "kind": "number", "unit_hint": "mg/L"},
    # --- pump construction ---
    {"key": "pump_configuration", "label": "Pump type / configuration", "kind": "text", "unit_hint": None},
    {"key": "orientation", "label": "Horizontal / vertical", "kind": "text", "unit_hint": None},
    {"key": "number_of_stages", "label": "Number of stages", "kind": "number", "unit_hint": None},
    {"key": "duty_standby", "label": "Duty / standby arrangement", "kind": "text", "unit_hint": None},
    {"key": "material_casing", "label": "Material: casing", "kind": "text", "unit_hint": None},
    {"key": "material_impeller", "label": "Material: impeller", "kind": "text", "unit_hint": None},
    {"key": "material_shaft", "label": "Material: shaft", "kind": "text", "unit_hint": None},
    {"key": "shaft_seal", "label": "Shaft seal / sealing", "kind": "text", "unit_hint": None},
    # --- motor / electrical ---
    {"key": "motor_power", "label": "Motor rating", "kind": "number", "unit_hint": "kW"},
    {"key": "motor_speed", "label": "Motor speed", "kind": "number", "unit_hint": "rpm"},
    {"key": "voltage", "label": "Supply voltage", "kind": "number", "unit_hint": "V"},
    {"key": "frequency", "label": "Frequency", "kind": "number", "unit_hint": "Hz"},
    {"key": "phase", "label": "Phase", "kind": "text", "unit_hint": None},
    {"key": "motor_enclosure", "label": "Motor enclosure / IP rating", "kind": "text", "unit_hint": None},
    {"key": "starting_method", "label": "Starting method (DOL / star-delta / VFD)", "kind": "text", "unit_hint": None},
    {"key": "min_efficiency", "label": "Minimum efficiency", "kind": "number", "unit_hint": "%"},
    # --- site / standards ---
    {"key": "ambient_temperature", "label": "Ambient temperature", "kind": "number", "unit_hint": "degC"},
    {"key": "site_altitude", "label": "Site altitude", "kind": "number", "unit_hint": "m"},
    {"key": "standards", "label": "Applicable standards", "kind": "text", "unit_hint": None},
]

PARAMETER_KEYS = [p["key"] for p in PARAMETER_CATALOGUE]

# Display groups so the UI can lay a pump's parameters out in readable blocks.
GROUPS = [
    ("duty", "Duty and operation"),
    ("fluid", "Liquid handled"),
    ("construction", "Pump construction and materials"),
    ("drive", "Motor and electrical"),
    ("site", "Site conditions"),
    ("standards", "Standards"),
]
_GROUP_BY_KEY = {
    "flow_rate": "duty", "total_head": "duty", "design_pressure": "duty", "npsh_available": "duty",
    "suction_condition": "duty", "suction_lift": "duty", "pump_speed": "duty", "operating_hours": "duty",
    "duty_standby": "duty",
    "fluid_type": "fluid", "fluid_temperature": "fluid", "specific_gravity": "fluid", "viscosity": "fluid",
    "ph": "fluid", "solids_content": "fluid", "max_solid_size": "fluid", "chloride_content": "fluid",
    "pump_configuration": "construction", "orientation": "construction", "number_of_stages": "construction",
    "material_casing": "construction", "material_impeller": "construction", "material_shaft": "construction",
    "shaft_seal": "construction",
    "motor_power": "drive", "motor_speed": "drive", "voltage": "drive", "frequency": "drive", "phase": "drive",
    "motor_enclosure": "drive", "starting_method": "drive", "min_efficiency": "drive",
    "ambient_temperature": "site", "site_altitude": "site",
    "standards": "standards",
}
for _p in PARAMETER_CATALOGUE:
    _p["group"] = _GROUP_BY_KEY[_p["key"]]      # KeyError here = a catalogue key was added without a group
GROUP_BY_KEY = _GROUP_BY_KEY
