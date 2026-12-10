"""Audit log: every action is written here with a timestamp and a user."""
from typing import Any

from sqlmodel import Session

from api.models import AuditEvent

# Action names used across the API (one place, so the UI can rely on them)
PACK_CREATED = "pack_created"
DOCUMENT_UPLOADED = "document_uploaded"
DOCUMENT_REPLACED = "document_replaced"
EXTRACTION_COMPLETED = "extraction_completed"
CHECKS_RUN = "checks_run"
FINDING_OPENED = "finding_opened"
FINDING_CLEARED = "finding_cleared"
FINDING_REOPENED = "finding_reopened"
FINDING_RESOLVED = "finding_resolved"
EXPLANATION_REQUESTED = "explanation_requested"
DRAFT_CREATED = "draft_created"
DRAFT_APPROVED = "draft_approved"
DRAFT_REJECTED = "draft_rejected"
DEMO_LOADED = "demo_loaded"
FIELD_CONFIRMED = "field_confirmed"
FIELD_CORRECTED = "field_corrected"


def log_event(
    session: Session,
    action: str,
    user: str,
    pack_id: str | None = None,
    target: str | None = None,
    details: dict[str, Any] | None = None,
) -> AuditEvent:
    """Add an audit event to the session. The caller commits it with the change it describes."""
    event = AuditEvent(pack_id=pack_id, user=user, action=action, target=target, details=details or {})
    session.add(event)
    return event
