"""All database reads and writes in one place.

To move to Azure Cosmos DB later, re-implement these functions; the routers don't touch SQL.
Functions add/modify rows; callers commit, so a change and its audit event are saved together.
"""
from sqlmodel import Session, col, select

from api.models import (
    AuditEvent,
    Document,
    DocumentVersion,
    Draft,
    Extraction,
    Finding,
    Pack,
    utcnow,
)

# ---- packs ----------------------------------------------------------------


def create_pack(session: Session, name: str, user: str, sample_pack_id: str | None = None) -> Pack:
    pack = Pack(name=name, sample_pack_id=sample_pack_id, created_by=user)
    session.add(pack)
    return pack


def list_packs(session: Session) -> list[Pack]:
    return list(session.exec(select(Pack).order_by(col(Pack.created_at).desc())))


def get_pack(session: Session, pack_id: str) -> Pack | None:
    return session.get(Pack, pack_id)


# ---- documents and versions -----------------------------------------------


def get_document(session: Session, pack_id: str, file_name: str) -> Document | None:
    stmt = select(Document).where(Document.pack_id == pack_id, Document.file_name == file_name)
    return session.exec(stmt).first()


def list_documents(session: Session, pack_id: str) -> list[Document]:
    stmt = select(Document).where(Document.pack_id == pack_id).order_by(col(Document.file_name))
    return list(session.exec(stmt))


def create_document(session: Session, pack_id: str, file_name: str) -> Document:
    doc = Document(pack_id=pack_id, file_name=file_name)
    session.add(doc)
    return doc


def add_version(
    session: Session, document: Document, storage_key: str, sha256: str, size_bytes: int, user: str
) -> DocumentVersion:
    """Record the next version of a document. Earlier versions are left untouched."""
    document.latest_version += 1
    version = DocumentVersion(
        document_id=document.id,
        version=document.latest_version,
        storage_key=storage_key,
        sha256=sha256,
        size_bytes=size_bytes,
        uploaded_by=user,
    )
    session.add(document)
    session.add(version)
    return version


def list_versions(session: Session, document_id: str) -> list[DocumentVersion]:
    stmt = (
        select(DocumentVersion)
        .where(DocumentVersion.document_id == document_id)
        .order_by(col(DocumentVersion.version))
    )
    return list(session.exec(stmt))


def get_version(session: Session, document_id: str, version: int) -> DocumentVersion | None:
    stmt = select(DocumentVersion).where(
        DocumentVersion.document_id == document_id, DocumentVersion.version == version
    )
    return session.exec(stmt).first()


# ---- extractions ----------------------------------------------------------


def save_extraction(
    session: Session, version_id: str, mode: str, source: str, duration_ms: float, result: dict
) -> Extraction:
    ext = Extraction(version_id=version_id, mode=mode, source=source, duration_ms=duration_ms, result=result)
    session.add(ext)
    return ext


def get_extraction(session: Session, version_id: str) -> Extraction | None:
    stmt = (
        select(Extraction)
        .where(Extraction.version_id == version_id)
        .order_by(col(Extraction.created_at).desc())
    )
    return session.exec(stmt).first()


def latest_extractions(session: Session, pack_id: str) -> list[tuple[Document, DocumentVersion, Extraction | None]]:
    """For each document in the pack: its latest version and that version's extraction."""
    rows = []
    for doc in list_documents(session, pack_id):
        version = get_version(session, doc.id, doc.latest_version)
        if version is None:
            continue
        rows.append((doc, version, get_extraction(session, version.id)))
    return rows


# ---- findings -------------------------------------------------------------


def list_findings(session: Session, pack_id: str, status: str | None = None) -> list[Finding]:
    stmt = select(Finding).where(Finding.pack_id == pack_id)
    if status:
        stmt = stmt.where(Finding.status == status)
    return list(session.exec(stmt.order_by(col(Finding.opened_at), col(Finding.key))))


def get_finding(session: Session, finding_id: str) -> Finding | None:
    return session.get(Finding, finding_id)


def save_finding(session: Session, finding: Finding) -> Finding:
    """Add a new finding or record a change to one."""
    finding.updated_at = utcnow()
    session.add(finding)
    return finding


# ---- drafts ---------------------------------------------------------------


def create_draft(session: Session, finding_id: str, subject: str, body: str, to: str, user: str) -> Draft:
    draft = Draft(finding_id=finding_id, subject=subject, body=body, to=to, created_by=user)
    session.add(draft)
    return draft


def get_draft(session: Session, draft_id: str) -> Draft | None:
    return session.get(Draft, draft_id)


def list_drafts(session: Session, finding_id: str) -> list[Draft]:
    stmt = select(Draft).where(Draft.finding_id == finding_id).order_by(col(Draft.created_at))
    return list(session.exec(stmt))


# ---- audit ----------------------------------------------------------------


def list_audit(session: Session, pack_id: str) -> list[AuditEvent]:
    stmt = select(AuditEvent).where(AuditEvent.pack_id == pack_id).order_by(col(AuditEvent.id))
    return list(session.exec(stmt))
