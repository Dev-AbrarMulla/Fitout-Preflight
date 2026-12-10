from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlmodel import Session

from api import audit
from api import repository as repo
from api.db import get_session
from api.deps import current_user, pack_or_404
from api.extraction_service import sample_pack_ids
from api.models import Pack
from api.pipeline import version_out

router = APIRouter(tags=["packs"])


class PackIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    sample_pack_id: str | None = None  # one of the 8 sample packs; lets saved mode find results by file name


@router.post("/packs", status_code=201)
def create_pack(body: PackIn, session: Session = Depends(get_session), user: str = Depends(current_user)):
    if body.sample_pack_id is not None and body.sample_pack_id not in sample_pack_ids():
        raise HTTPException(422, f"Unknown sample_pack_id {body.sample_pack_id!r}")
    pack = repo.create_pack(session, body.name, user, body.sample_pack_id)
    audit.log_event(session, audit.PACK_CREATED, user, pack.id, details=body.model_dump())
    session.commit()
    return {"pack_id": pack.id}


@router.get("/packs")
def list_packs(session: Session = Depends(get_session)):
    return repo.list_packs(session)


@router.get("/packs/{pack_id}")
def get_pack(pack: Pack = Depends(pack_or_404), session: Session = Depends(get_session)):
    """The pack, the latest version of each document with its extraction, and all findings."""
    documents = [
        {"file_name": doc.file_name, **version_out(version, ext), "result": ext.result if ext else None}
        for doc, version, ext in repo.latest_extractions(session, pack.id)
    ]
    return {**pack.model_dump(), "documents": documents, "findings": repo.list_findings(session, pack.id)}


@router.get("/packs/{pack_id}/findings")
def list_findings(status: str | None = None, pack: Pack = Depends(pack_or_404), session: Session = Depends(get_session)):
    return repo.list_findings(session, pack.id, status)


@router.get("/packs/{pack_id}/audit")
def list_audit(pack: Pack = Depends(pack_or_404), session: Session = Depends(get_session)):
    return repo.list_audit(session, pack.id)
