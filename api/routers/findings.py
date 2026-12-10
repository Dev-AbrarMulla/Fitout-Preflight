"""Coordinator actions on a finding. Approving a draft only records the decision: nothing is ever sent."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlmodel import Session

from api import audit, integrations
from api import repository as repo
from api.db import get_session
from api.deps import current_user
from api.models import Draft, Finding, utcnow
from api.pipeline import finding_dict, pack_dict

router = APIRouter(tags=["findings"])


class ResolveIn(BaseModel):
    note: str = Field(min_length=1, max_length=2000)


class DecisionIn(BaseModel):
    note: str | None = Field(default=None, max_length=2000)


def finding_or_404(finding_id: str, session: Session = Depends(get_session)) -> Finding:
    finding = repo.get_finding(session, finding_id)
    if finding is None:
        raise HTTPException(404, f"Finding {finding_id!r} not found")
    return finding


def draft_or_404(draft_id: str, session: Session = Depends(get_session)) -> Draft:
    draft = repo.get_draft(session, draft_id)
    if draft is None:
        raise HTTPException(404, f"Draft {draft_id!r} not found")
    return draft


def require_open(finding: Finding) -> None:
    if finding.status != "open":
        raise HTTPException(409, f"Finding {finding.id!r} is {finding.status}, not open")


@router.get("/findings/{finding_id}")
def get_finding(finding: Finding = Depends(finding_or_404), session: Session = Depends(get_session)):
    return {**finding.model_dump(), "drafts": repo.list_drafts(session, finding.id)}


@router.post("/findings/{finding_id}/explain")
def explain(finding: Finding = Depends(finding_or_404), session: Session = Depends(get_session), user: str = Depends(current_user)):
    """The cited DDA explanation (Person 3's module, or the placeholder)."""
    result = integrations.explain(finding_dict(finding))
    audit.log_event(session, audit.EXPLANATION_REQUESTED, user, finding.pack_id, finding.id, result)
    session.commit()
    return {"finding_id": finding.id, **result}


@router.post("/findings/{finding_id}/draft", status_code=201)
def draft(finding: Finding = Depends(finding_or_404), session: Session = Depends(get_session), user: str = Depends(current_user)):
    """Draft a correction email for a person to approve or reject. It is not sent."""
    require_open(finding)
    result = integrations.draft_correction(finding_dict(finding), pack_dict(session, repo.get_pack(session, finding.pack_id)))
    row = repo.create_draft(session, finding.id, result["subject"], result["body"], result["to"], user)
    audit.log_event(session, audit.DRAFT_CREATED, user, finding.pack_id, row.id, {"finding_id": finding.id, **result})
    body = row.model_dump()  # before commit: committing expires the row
    session.commit()
    return body


def _decide(draft: Draft, status: str, action: str, body: DecisionIn, session: Session, user: str) -> dict:
    if draft.status != "pending":
        raise HTTPException(409, f"Draft {draft.id!r} is already {draft.status}")
    draft.status, draft.decided_by, draft.decided_at, draft.decision_note = status, user, utcnow(), body.note
    session.add(draft)
    pack_id = repo.get_finding(session, draft.finding_id).pack_id
    audit.log_event(session, action, user, pack_id, draft.id, {"finding_id": draft.finding_id, "note": body.note, "sent": False})
    result = {**draft.model_dump(), "sent": False}
    session.commit()
    return result


@router.post("/drafts/{draft_id}/approve")
def approve(body: DecisionIn | None = None, draft: Draft = Depends(draft_or_404), session: Session = Depends(get_session), user: str = Depends(current_user)):
    """Record that the coordinator approved the draft. Nothing is sent: they send it themselves."""
    return _decide(draft, "approved", audit.DRAFT_APPROVED, body or DecisionIn(), session, user)


@router.post("/drafts/{draft_id}/reject")
def reject(body: DecisionIn | None = None, draft: Draft = Depends(draft_or_404), session: Session = Depends(get_session), user: str = Depends(current_user)):
    return _decide(draft, "rejected", audit.DRAFT_REJECTED, body or DecisionIn(), session, user)


@router.post("/findings/{finding_id}/resolve")
def resolve(body: ResolveIn, finding: Finding = Depends(finding_or_404), session: Session = Depends(get_session), user: str = Depends(current_user)):
    """Mark an open finding resolved by a person, with a note. It stays resolved while the checks still detect it."""
    require_open(finding)
    finding.status, finding.resolution_note = "resolved", body.note
    repo.save_finding(session, finding)
    audit.log_event(session, audit.FINDING_RESOLVED, user, finding.pack_id, finding.id, {"key": finding.key, "note": body.note})
    result = finding.model_dump()
    session.commit()
    return result
