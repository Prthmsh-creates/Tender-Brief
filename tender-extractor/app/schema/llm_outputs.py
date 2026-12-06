"""What we ASK the AI to return, one small model per task.

Why separate from models.py? The AI returns lightweight objects (evidence has no
file_name/verified yet). Our code then checks, repairs and enriches them into the
final schema. Small per-task outputs also keep each AI answer short and reliable.
"""
from typing import List, Literal, Optional

from pydantic import BaseModel, Field

from app.schema.models import ConditionCategory, ConflictKind, ParamStatus, Severity

FileRole = Literal["main_tender", "corrigendum", "annexure", "boq", "drawing", "other"]


class LLMEvidence(BaseModel):
    file_id: str
    locator: str = ""                  # copied from the page label, e.g. "p. 17"
    clause: Optional[str] = None
    snippet: str                       # verbatim quote, we verify it exists


# ---- task 1: pack map ----
class PackFileRole(BaseModel):
    file_id: str
    role: FileRole = "other"


class Amendment(BaseModel):
    kind: Literal["amendment", "superseded_document", "precedence_rule"]
    what_changed: str
    old_value: Optional[str] = None
    new_value: Optional[str] = None
    evidence: List[LLMEvidence] = Field(default_factory=list)


class PackMap(BaseModel):
    title: Optional[str] = None
    issuer: Optional[str] = None
    tender_number: Optional[str] = None
    file_roles: List[PackFileRole] = Field(default_factory=list)
    amendments: List[Amendment] = Field(default_factory=list)


# ---- task 2: discover pumps ----
class DiscoveredPump(BaseModel):
    pump_type: str
    application: Optional[str] = None
    tags: Optional[str] = None
    data_sheet_ref: Optional[str] = None
    quantity_value: Optional[float] = None
    quantity_unit: Optional[str] = "nos"
    evidence: List[LLMEvidence] = Field(default_factory=list)


class ExcludedLLM(BaseModel):
    name: str
    reason: str
    evidence: List[LLMEvidence] = Field(default_factory=list)


class NonPumpLLM(BaseModel):
    name: str
    quantity_text: Optional[str] = None
    evidence: List[LLMEvidence] = Field(default_factory=list)


class PumpDiscovery(BaseModel):
    pumps: List[DiscoveredPump] = Field(default_factory=list)
    excluded: List[ExcludedLLM] = Field(default_factory=list)
    non_pump_items: List[NonPumpLLM] = Field(default_factory=list)


# ---- task 3: one pump's details ----
class ParamLLM(BaseModel):
    key: str
    label: str = ""
    value: Optional[float] = None
    value_max: Optional[float] = None
    value_text: Optional[str] = None
    unit: Optional[str] = None
    status: ParamStatus = "stated"
    qualifier: Optional[str] = None
    note: Optional[str] = None
    evidence: List[LLMEvidence] = Field(default_factory=list)


SpecialCategory = Literal["approved_makes", "testing_inspection", "performance_guarantee", "accessories_scope",
                          "spares_service", "noise_vibration", "operation_control", "construction_detail", "other"]
CriticalType = Literal["disqualification", "deadline", "money", "compliance"]


class SpecialLLM(BaseModel):
    text: str
    category: SpecialCategory = "other"
    evidence: List[LLMEvidence] = Field(default_factory=list)


class PumpDetail(BaseModel):
    parameters: List[ParamLLM] = Field(default_factory=list)
    special_requirements: List[SpecialLLM] = Field(default_factory=list)


# ---- task 4: conditions ----
class ConditionLLM(BaseModel):
    category: ConditionCategory
    title: str
    summary: str
    severity: Severity
    severity_reason: str
    critical_type: Optional[CriticalType] = None
    value: Optional[float] = None
    unit: Optional[str] = None
    value_text: Optional[str] = None
    evidence: List[LLMEvidence] = Field(default_factory=list)


class ConditionList(BaseModel):
    conditions: List[ConditionLLM] = Field(default_factory=list)


# ---- task 5: conflicts review ----
class ConflictLLM(BaseModel):
    kind: ConflictKind
    description: str
    evidence: List[LLMEvidence] = Field(default_factory=list)


class ConflictList(BaseModel):
    conflicts: List[ConflictLLM] = Field(default_factory=list)
