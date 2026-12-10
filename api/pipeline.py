"""Upload or replace one file, then re-check the pack. Used by the API and the demo loader."""
import hashlib

from sqlmodel import Session

from api import audit
from api import repository as repo
from api.config import settings
from api.extraction_service import extract
from api.integrations import run_checks
from api.models import Document, DocumentVersion, Extraction, Finding, Pack
from api.storage import get_storage, version_key


def version_out(version: DocumentVersion, extraction: Extraction | None) -> dict:
    return {
        "version": version.version,
        "sha256": version.sha256,
        "size_bytes": version.size_bytes,
        "uploaded_by": version.uploaded_by,
        "uploaded_at": version.uploaded_at,
        "extraction": None
        if extraction is None
        else {"mode": extraction.mode, "source": extraction.source, "duration_ms": extraction.duration_ms},
    }


def pack_dict(session: Session, pack: Pack) -> dict:
    """The pack in the handover format, with the latest version of each document (what the checks receive)."""
    return {"pack_id": pack.id, "documents": [e.result for _, _, e in repo.latest_extractions(session, pack.id) if e]}


def finding_dict(finding: Finding) -> dict:
    """A stored finding in the shape the checks produced it (what the guidance module receives)."""
    return {"finding_id": finding.key, **finding.model_dump(include={"type", "field", "documents", "values", "detail", "needs_review"})}


def recheck(session: Session, pack: Pack, user: str) -> dict:
    """Run the checks on stored extractions (nothing is read again) and update findings by their stable id."""
    detected = {f["finding_id"]: f for f in run_checks(pack_dict(session, pack))}
    changes = {"cleared": [], "still_open": [], "new": [], "reopened": []}

    def record(finding: Finding, bucket: str | None, action: str | None) -> None:
        repo.save_finding(session, finding)
        if action:
            audit.log_event(session, action, user, pack.id, finding.id, {"key": finding.key, "detail": finding.detail})
        if bucket:
            changes[bucket].append(finding)

    for finding in repo.list_findings(session, pack.id):
        found = detected.pop(finding.key, None)
        if found is None:
            if finding.status != "cleared":  # open or resolved, and the problem is gone
                finding.status = "cleared"
                record(finding, "cleared", audit.FINDING_CLEARED)
            continue
        for name in ("type", "field", "documents", "values", "detail", "needs_review"):
            setattr(finding, name, found[name])
        if finding.status == "cleared":
            finding.status = "open"
            record(finding, "reopened", audit.FINDING_REOPENED)
        else:  # open stays open; resolved stays resolved (a person decided) and is not reported as open
            record(finding, "still_open" if finding.status == "open" else None, None)

    for key, found in detected.items():
        finding = Finding(pack_id=pack.id, key=key, **{k: found[k] for k in ("type", "field", "documents", "values", "detail", "needs_review")})
        record(finding, "new", audit.FINDING_OPENED)

    audit.log_event(session, audit.CHECKS_RUN, user, pack.id, details={k: len(v) for k, v in changes.items()})
    return changes


def ingest(session: Session, pack: Pack, files: list[tuple[str, bytes, Document | None]], user: str) -> dict:
    """Add a new version of each (file_name, data, existing document or None) and re-check the pack once.

    Only these files are extracted; the other documents' stored extractions are reused.
    Everything is committed together, so a failure leaves the pack unchanged.
    """
    # Extract everything first: if any file can't be read, nothing is stored.
    extracted = [(name, data, doc, *extract(data, name, pack.sample_pack_id, doc is not None)) for name, data, doc in files]

    documents = []
    for file_name, data, document, result, source, duration_ms in extracted:
        action = audit.DOCUMENT_REPLACED if document else audit.DOCUMENT_UPLOADED
        document = document or repo.create_document(session, pack.id, file_name)
        key = version_key(pack.id, file_name, document.latest_version + 1)
        get_storage().save(key, data)
        sha256 = hashlib.sha256(data).hexdigest()
        version = repo.add_version(session, document, key, sha256, len(data), user)
        extraction = repo.save_extraction(session, version.id, settings.extraction_mode, source, duration_ms, result)
        audit.log_event(session, action, user, pack.id, file_name, {"version": version.version, "sha256": sha256})
        audit.log_event(
            session, audit.EXTRACTION_COMPLETED, user, pack.id, file_name,
            {"version": version.version, "mode": extraction.mode, "source": source, "duration_ms": duration_ms,
             "document_type": result.get("document_type")},
        )
        documents.append({"file_name": file_name, **version_out(version, extraction), "result": result})

    changes = recheck(session, pack, user)
    response = {  # built before commit: committing expires the loaded rows
        "documents": documents,
        "changes": {bucket: [f.model_dump() for f in found] for bucket, found in changes.items()},
    }
    session.commit()
    return response
