"""Rule settings. Change these, not the rule code.

The document types and fields come from the project scope (README) and the
extraction field table (extraction/README.md). They are NOT yet verified against
current DDA requirements.
"""

RULESET_VERSION = "1.0"

# C1: every pack needs at least one of each.
REQUIRED_DOCUMENT_TYPES = ["appointment_letter", "ejari", "noc", "drawing"]

# C2: a pack should hold only one of each of these (it may hold several drawings).
SINGLE_DOCUMENT_TYPES = ["appointment_letter", "ejari", "noc"]

# F1: fields each document type must contain. Only fields the rules depend on.
REQUIRED_FIELDS = {
    "appointment_letter": ["unit_number", "tenant_name", "contractor_name"],
    "ejari": ["unit_number", "tenant_name"],
    "noc": ["unit_number", "tenant_name", "contractor_name", "drawing_number", "drawing_revision"],
    "drawing": ["unit_number", "tenant_name", "contractor_name", "drawing_number", "drawing_revision"],
}

# X1-X3: fields that must agree across every document that has them.
# document_date is deliberately not compared: documents are issued on different days
# (the corrected NOC in pack_02 has a new date and must still clear the issue).
COMPARED_FIELDS = {
    "unit_number": "X1",
    "tenant_name": "X2",
    "contractor_name": "X3",
}

# D1, D2, R1-R3: where the approved drawing number and revision come from, in order.
# The NOC is the landlord's approval; without it, use the appointment letter.
APPROVAL_SOURCES = ["noc", "appointment_letter"]

DOCUMENT_LABELS = {
    "appointment_letter": "appointment letter",
    "ejari": "Ejari",
    "noc": "NOC",
    "drawing": "drawing",
    "other": "unrecognised document",
}

FIELD_LABELS = {
    "unit_number": "unit number",
    "tenant_name": "tenant name",
    "contractor_name": "contractor name",
    "drawing_number": "drawing number",
    "drawing_revision": "drawing revision",
    "document_date": "document date",
    "document_type": "document type",
}
