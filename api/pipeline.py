"""Upload or replace one file, then re-check the pack. Used by the API and the demo loader."""
import copy
import hashlib
import json
from datetime import date

from fastapi import HTTPException
from sqlmodel import Session

from api import audit
from api import repository as repo
from api.config import settings
from api.extraction_service import RAW_KEY, extract
from api.integrations import run_checks
from api.models import Document, DocumentVersion, Extraction, Finding, Pack, utcnow
from api.storage import get_storage, raw_result_key, version_key
from extraction.build_handover import normalise

DOCUMENT_TYPES = ("appointment_letter", "ejari", "noc", "drawing", "other")
REVIEWABLE_FIELDS = ("document_type", "unit_number", "tenant_name", "contractor_name",
                     "drawing_number", "drawing_revision", "document_date")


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
        raw = result.pop(RAW_KEY, None)  # live mode only: Azure's full answer, kept as a file, not in the result
        action = audit.DOCUMENT_REPLACED if document else audit.DOCUMENT_UPLOADED
        document = document or repo.create_document(session, pack.id, file_name)
        key = version_key(pack.id, file_name, document.latest_version + 1)
        get_storage().save(key, data)
        if raw is not None:
            get_storage().save(raw_result_key(pack.id, file_name, document.latest_version + 1),
                               json.dumps(raw, indent=2).encode("utf-8"))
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


def review_field(session: Session, pack: Pack, document: Document, field: str, action: str,
                 value: str | None, note: str | None, user: str) -> dict:
    """A person confirms or corrects one extracted value of the latest version, then the pack is re-checked.

    The original extraction is kept; the reviewed result is saved as a new extraction of the same version
    (mode "reviewed"), so the checks use it from now on. Replacing the file starts again from a fresh extraction.
    """
    if field not in REVIEWABLE_FIELDS:
        raise HTTPException(422, f"Unknown field {field!r}; choose one of {REVIEWABLE_FIELDS}")
    value = value.strip() if isinstance(value, str) else None
    if action == "correct" and not value:
        raise HTTPException(422, "A correction needs a non-empty value")
    if action == "correct" and field == "document_type" and value not in DOCUMENT_TYPES:
        raise HTTPException(422, f"document_type must be one of {DOCUMENT_TYPES}")
    if action == "correct" and field == "document_date":
        try:
            date.fromisoformat(value)
        except ValueError:
            raise HTTPException(422, "document_date must be YYYY-MM-DD, e.g. 2026-11-09") from None

    version = repo.get_version(session, document.id, document.latest_version)
    current = repo.get_extraction(session, version.id) if version else None
    if current is None:
        raise HTTPException(409, f"{document.file_name!r} has no extraction to review")

    result = copy.deepcopy(current.result)
    reviewed = {"action": action, "by": user, "at": utcnow().isoformat(), "note": note}
    if field == "document_type":
        original = result.get("document_type")
        result["document_type"] = original if action == "confirm" else value
        result["document_type_needs_review"] = False
        result["document_type_reviewed"] = {**reviewed, "original_value": original}
        new_value = result["document_type"]
    else:
        entry = dict(result.setdefault("fields", {}).get(field) or
                     {"value": None, "normalized": None, "confidence": None, "page": None, "regions": []})
        original = entry.get("value")
        if action == "correct":
            entry["value"] = value
            entry["normalized"] = normalise(value, field)
        entry["needs_review"] = False
        entry["reviewed"] = {**reviewed, "original_value": original}
        result["fields"][field] = entry
        new_value = entry["value"]

    extraction = repo.save_extraction(session, version.id, "reviewed", f"{action} by {user}", 0.0, result)
    audit.log_event(
        session, audit.FIELD_CONFIRMED if action == "confirm" else audit.FIELD_CORRECTED, user, pack.id,
        document.file_name, {"version": version.version, "field": field, "original_value": original,
                             "value": new_value, "note": note},
    )
    changes = recheck(session, pack, user)
    response = {  # built before commit: committing expires the loaded rows
        "file_name": document.file_name,
        "field": field,
        **version_out(version, extraction),
        "result": result,
        "changes": {bucket: [f.model_dump() for f in found] for bucket, found in changes.items()},
    }
    session.commit()
    return response
