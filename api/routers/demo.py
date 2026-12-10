from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session

from api import audit
from api import repository as repo
from api.config import settings
from api.db import get_session
from api.deps import current_user
from api.extraction_service import sample_pack_ids
from api.pipeline import ingest

router = APIRouter(tags=["demo"])


def _summary(step: dict) -> dict:
    return {"documents": [{"file_name": d["file_name"], "version": d["version"]} for d in step["documents"]], "changes": step["changes"]}


@router.post("/demo/load/{sample_pack_id}", status_code=201)
def load_sample_pack(
    sample_pack_id: str,
    with_replacement: bool = False,
    session: Session = Depends(get_session),
    user: str = Depends(current_user),
):
    """Load one of the 8 sample packs through the normal upload path. With `with_replacement=true`,
    also replace the file(s) in samples/replacements/<pack> to show the live re-check."""
    if sample_pack_id not in sample_pack_ids():
        raise HTTPException(404, f"Unknown sample pack {sample_pack_id!r}; choose one of {sorted(sample_pack_ids())}")
    replacements = sorted((settings.samples_dir / "replacements" / sample_pack_id).glob("*.pdf"))
    if with_replacement and not replacements:
        raise HTTPException(404, f"{sample_pack_id!r} has no replacement file")

    pack = repo.create_pack(session, f"Demo: {sample_pack_id}", user, sample_pack_id)
    audit.log_event(session, audit.DEMO_LOADED, user, pack.id, details={"sample_pack_id": sample_pack_id, "with_replacement": with_replacement})
    session.commit()
    # Same path as a coordinator: one multi-file upload, then each replacement as its own PUT.
    pdfs = sorted((settings.samples_dir / "packs" / sample_pack_id).glob("*.pdf"))
    upload = ingest(session, pack, [(pdf.name, pdf.read_bytes(), None) for pdf in pdfs], user)
    replaced = [
        ingest(session, pack, [(pdf.name, pdf.read_bytes(), repo.get_document(session, pack.id, pdf.name))], user)
        for pdf in (replacements if with_replacement else [])
    ]
    return {"pack_id": pack.id, "upload": _summary(upload), "replacements": [_summary(r) for r in replaced]}
