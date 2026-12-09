"""Shared data models for Fit-Out Preflight.

Input models mirror the extraction handover format (data/extracted/<pack_id>.json).
Output models (Finding, PackResult) are what the rest of the team builds on:
explanations (Person 3), the interface (Person 4) and the backend (Person 5).
"""

from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


# --------------------------------------------------------------------------
# Input: extraction handover
# --------------------------------------------------------------------------

DocumentType = Literal["appointment_letter", "ejari", "noc", "drawing", "other"]
_KNOWN_TYPES = {"appointment_letter", "ejari", "noc", "drawing", "other"}


class ExtractedField(BaseModel):
    model_config = ConfigDict(extra="ignore")

    value: Optional[str] = None          # exactly as written on the document
    normalized: Optional[str] = None     # cleaned by extraction, used for comparing
    confidence: Optional[float] = None
    page: Optional[int] = None
    regions: List[dict] = Field(default_factory=list)
    needs_review: bool = False


class ExtractedDocument(BaseModel):
    model_config = ConfigDict(extra="ignore")

    file_name: str
    document_type: DocumentType = "other"
    document_type_confidence: Optional[float] = None
    document_type_needs_review: bool = False
    page_count: Optional[int] = None
    fields: Dict[str, ExtractedField] = Field(default_factory=dict)

    @field_validator("document_type", mode="before")
    @classmethod
    def _unknown_type_is_other(cls, v):
        """Missing or unexpected types (None, "invoice", "NOC ") become "other" instead of failing."""
        v = str(v).strip().lower() if v is not None else ""
        return v if v in _KNOWN_TYPES else "other"

    @field_validator("fields", mode="before")
    @classmethod
    def _drop_null_fields(cls, v):
        """A field given as null is treated as not extracted."""
        if not v:
            return {}
        return {k: f for k, f in v.items() if f is not None}

    def field(self, name: str) -> ExtractedField:
        """The named field, or an empty one if extraction did not return it."""
        return self.fields.get(name) or ExtractedField()


class ExtractedPack(BaseModel):
    model_config = ConfigDict(extra="ignore")

    pack_id: str
    analyzer_id: Optional[str] = None
    extracted_at: Optional[str] = None
    review_threshold: Optional[float] = None
    documents: List[ExtractedDocument] = Field(default_factory=list)


# --------------------------------------------------------------------------
# Output: findings
# --------------------------------------------------------------------------

FindingType = Literal[
    "missing_document",         # C1
    "duplicate_document",       # C2
    "unrecognised_document",    # C3
    "missing_field",            # F1
    "mismatch",                 # X1 unit, X2 tenant, X3 contractor
    "missing_drawing",          # D1
    "unreferenced_drawing",     # D2
    "outdated_revision",        # R1
    "unapproved_revision",      # R2
    "revision_mismatch",        # R2 (revisions differ but cannot be ordered, e.g. P1 vs C1)
    "conflicting_approvals",    # R3
]

Severity = Literal["blocker", "warning"]


class Evidence(BaseModel):
    """One value a finding is based on, with where it came from."""

    file_name: str
    document_type: str
    field: str
    value: Optional[str] = None          # show this in the UI
    normalized: Optional[str] = None
    confidence: Optional[float] = None
    page: Optional[int] = None
    regions: List[dict] = Field(default_factory=list)
    needs_review: bool = False


class Finding(BaseModel):
    id: str                  # stable across re-checks, e.g. "mismatch:unit_number:noc.pdf"
    rule_id: str             # C1, C2, C3, F1, X1-X3, D1, D2, R1-R3 (use to pick the guideline citation)
    type: FindingType
    severity: Severity
    field: str
    documents: List[str]     # the files at fault (empty when the problem is something absent)
    expected: Optional[str] = None   # majority / approved / required value, when there is one
    evidence: List[Evidence] = Field(default_factory=list)
    needs_review: bool = False       # true if any value it relies on is low-confidence
    detail: str


class ReviewItem(BaseModel):
    """A low-confidence value the coordinator should confirm. Not an issue by itself."""

    file_name: str
    field: str               # a field name, or "document_type"
    value: Optional[str] = None
    confidence: Optional[float] = None
    page: Optional[int] = None


PackStatus = Literal["not_ready", "check_first", "ready"]


class PackResult(BaseModel):
    pack_id: str
    ruleset_version: str
    status: PackStatus       # not_ready: any blocker; check_first: warnings only; ready: no findings
    blocker_count: int
    warning_count: int
    findings: List[Finding]
    review_items: List[ReviewItem]


class FindingDiff(BaseModel):
    """What changed between two checks of the same pack (e.g. after a file is replaced)."""

    cleared: List[str]       # finding ids that went away
    opened: List[str]        # finding ids that are new
    unchanged: List[str]
