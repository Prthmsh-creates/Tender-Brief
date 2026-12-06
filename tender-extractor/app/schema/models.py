"""The output schema (Pydantic). This is the 'contract' between every module.

Design rules (they matter for a future database):
* Stable field names. Parameter keys come from parameter_catalogue.py.
* Numbers and units are SEPARATE fields: value=1250, unit="m3/h".
* Every extracted item carries Evidence (file + page/sheet/clause + snippet).
* Missing information is explicit (status="not_stated"), never guessed.
"""
from typing import List, Literal, Optional

from pydantic import BaseModel, Field, model_validator

SCHEMA_VERSION = "1.0"

ParamStatus = Literal["stated", "not_stated", "amended", "conflicting"]
Severity = Literal["CRITICAL", "ROUTINE"]
ConditionCategory = Literal[
    "eligibility", "documents", "deadline", "deposit_fee", "penalty",
    "payment", "contract_terms", "site_delivery", "legal", "other",
]
ConflictKind = Literal[
    "corrigendum_change", "superseded_source", "cross_file_mismatch",
    "internal_inconsistency", "unrealistic_value",
]


class Evidence(BaseModel):
    file_id: str
    file_name: str
    locator: str                       # "p. 12", "Sheet 'BOQ' rows 1-50"
    clause: Optional[str] = None       # "6.7.2" if the tender names one
    snippet: str                       # short verbatim quote from the source
    verified: bool = False             # set by verify step: snippet really exists in the source
    match: str = "exact"               # "approximate" when matched against text read from an image


class PumpParameter(BaseModel):
    key: str
    label: str
    value: Optional[float] = None      # numeric value ("1250")
    value_max: Optional[float] = None  # upper end if the tender gives a range
    value_text: Optional[str] = None   # for non-numeric values ("Raw river water")
    unit: Optional[str] = None         # ALWAYS separate from the value ("m3/h")
    status: ParamStatus = "stated"
    group: Optional[str] = None        # display group: duty, fluid, construction, drive, site, standards
    qualifier: Optional[str] = None    # "rated", "minimum", "maximum"... when a key has several values
    note: Optional[str] = None
    # Standardised copy for databases: LPS -> m3/h, kg/cm2 -> bar, hp -> kW ... (done in code, not by the AI)
    value_std: Optional[float] = None
    value_max_std: Optional[float] = None
    unit_std: Optional[str] = None
    checks: List[str] = Field(default_factory=list)  # automatic warnings, e.g. "unverified_quote"
    evidence: List[Evidence] = Field(default_factory=list)

    @model_validator(mode="after")
    def _not_stated_must_be_empty(self):
        # Guard against invented values: a "not_stated" parameter may not carry data.
        if self.status == "not_stated" and (
            self.value is not None or self.value_text or self.value_max is not None
        ):
            raise ValueError("A parameter marked not_stated must not contain a value.")
        return self


class Quantity(BaseModel):
    value: Optional[float] = None
    unit: Optional[str] = "nos"
    status: ParamStatus = "stated"
    evidence: List[Evidence] = Field(default_factory=list)


class SpecialRequirement(BaseModel):
    text: str
    category: str = "other"            # approved_makes, testing_inspection, spares_service ...
    common: bool = False               # True when the same clause applies to most pumps
    evidence: List[Evidence] = Field(default_factory=list)


class Pump(BaseModel):
    pump_id: str
    pump_type: str                     # as the tender names it
    tags: Optional[str] = None         # tag numbers, e.g. "RWP-101 to 104"
    data_sheet_ref: Optional[str] = None
    application: Optional[str] = None  # e.g. "raw water intake"
    quantity: Quantity = Field(default_factory=lambda: Quantity(status="not_stated"))
    parameters: List[PumpParameter] = Field(default_factory=list)
    special_requirements: List[SpecialRequirement] = Field(default_factory=list)


class NonPumpItem(BaseModel):
    """Valves, cranes, panels... kept apart so they never pollute the pump list."""
    name: str
    quantity_text: Optional[str] = None
    evidence: List[Evidence] = Field(default_factory=list)


class ExcludedItem(BaseModel):
    """Things deliberately NOT treated as requirements (existing pumps 'for reference only', etc.)."""
    name: str
    reason: str
    evidence: List[Evidence] = Field(default_factory=list)


class CommonRequirement(BaseModel):
    """A clause that applies to several pumps, shown once instead of repeated per pump."""
    text: str
    category: str = "other"
    pump_ids: List[str] = Field(default_factory=list)
    evidence: List[Evidence] = Field(default_factory=list)


class Condition(BaseModel):
    condition_id: str
    category: ConditionCategory
    title: str
    summary: str
    severity: Severity
    severity_reason: str               # WHY it is critical (disqualification risk, hard deadline...)
    critical_type: Optional[str] = None  # disqualification | deadline | money | compliance (CRITICAL only)
    value: Optional[float] = None      # e.g. EMD amount
    unit: Optional[str] = None         # e.g. "INR"
    value_text: Optional[str] = None   # e.g. a date or a clause reference
    evidence: List[Evidence] = Field(default_factory=list)


class Conflict(BaseModel):
    kind: ConflictKind
    description: str
    evidence: List[Evidence] = Field(default_factory=list)


class MissingItem(BaseModel):
    pump_id: str
    key: str
    label: str


class FileInfo(BaseModel):
    file_id: str
    name: str
    role: str = "other"                # main | corrigendum | annexure | boq | drawing | other
    status: str = "ok"                 # ok | partial | failed
    message: str = ""
    pages: int = 0                     # pages or sheet-chunks read
    ai_read_pages: int = 0             # scanned pages / images read by the AI
    unread_pages: int = 0              # pages from which no text could be obtained


class TenderMeta(BaseModel):
    title: Optional[str] = None
    issuer: Optional[str] = None
    tender_number: Optional[str] = None


class TenderResult(BaseModel):
    schema_version: str = SCHEMA_VERSION
    tender: TenderMeta = Field(default_factory=TenderMeta)
    files: List[FileInfo] = Field(default_factory=list)
    pumps: List[Pump] = Field(default_factory=list)
    non_pump_items: List[NonPumpItem] = Field(default_factory=list)
    excluded_items: List[ExcludedItem] = Field(default_factory=list)
    common_requirements: List[CommonRequirement] = Field(default_factory=list)
    conditions: List[Condition] = Field(default_factory=list)
    conflicts: List[Conflict] = Field(default_factory=list)
    missing_data: List[MissingItem] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)  # e.g. "page X could not be read"
