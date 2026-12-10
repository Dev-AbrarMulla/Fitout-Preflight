"""Database tables.

JSON values (extraction results, finding values, audit details) are stored as JSON columns,
so each row maps one-to-one onto a document if we move to Azure Cosmos DB later.
Only api/repository.py reads or writes these tables.
"""
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import JSON, Column, UniqueConstraint
from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


class Pack(SQLModel, table=True):
    __tablename__ = "packs"
    id: str = Field(default_factory=lambda: new_id("pk"), primary_key=True)
    name: str
    # Set when the pack is one of the synthetic samples (used by saved extraction mode)
    sample_pack_id: str | None = None
    created_by: str = "coordinator"
    created_at: datetime = Field(default_factory=utcnow)


class Document(SQLModel, table=True):
    """One file in a pack (e.g. noc.pdf). Its contents live in DocumentVersion rows."""
    __tablename__ = "documents"
    __table_args__ = (UniqueConstraint("pack_id", "file_name"),)
    id: str = Field(default_factory=lambda: new_id("doc"), primary_key=True)
    pack_id: str = Field(foreign_key="packs.id", index=True)
    file_name: str
    latest_version: int = 0
    created_at: datetime = Field(default_factory=utcnow)


class DocumentVersion(SQLModel, table=True):
    """Every upload or replacement is a new version. Versions are never overwritten."""
    __tablename__ = "document_versions"
    __table_args__ = (UniqueConstraint("document_id", "version"),)
    id: str = Field(default_factory=lambda: new_id("ver"), primary_key=True)
    document_id: str = Field(foreign_key="documents.id", index=True)
    version: int
    storage_key: str
    sha256: str
    size_bytes: int
    uploaded_by: str = "coordinator"
    uploaded_at: datetime = Field(default_factory=utcnow)


class Extraction(SQLModel, table=True):
    """The handover document produced for one version (saved or live mode)."""
    __tablename__ = "extractions"
    id: str = Field(default_factory=lambda: new_id("ext"), primary_key=True)
    version_id: str = Field(foreign_key="document_versions.id", index=True)
    mode: str  # "saved" | "live"
    source: str = ""  # where the saved result came from, or the analyzer for live
    duration_ms: float = 0.0
    result: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    created_at: datetime = Field(default_factory=utcnow)


class Finding(SQLModel, table=True):
    """One issue found by the checks, kept across re-checks (its status changes, the row stays)."""
    __tablename__ = "findings"
    __table_args__ = (UniqueConstraint("pack_id", "key"),)
    id: str = Field(default_factory=lambda: new_id("fnd"), primary_key=True)
    pack_id: str = Field(foreign_key="packs.id", index=True)
    key: str  # the checks' stable finding_id, e.g. "mismatch:unit_number:noc.pdf"
    type: str  # missing_document | mismatch | outdated_revision
    field: str
    documents: list[str] = Field(default_factory=list, sa_column=Column(JSON))
    values: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    detail: str = ""
    needs_review: bool = False
    status: str = "open"  # open | cleared | resolved
    resolution_note: str | None = None
    opened_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class Draft(SQLModel, table=True):
    """A correction-email draft. Approving only records the decision; nothing is sent."""
    __tablename__ = "drafts"
    id: str = Field(default_factory=lambda: new_id("drf"), primary_key=True)
    finding_id: str = Field(foreign_key="findings.id", index=True)
    subject: str
    body: str
    to: str = ""
    status: str = "pending"  # pending | approved | rejected
    created_by: str = "coordinator"
    created_at: datetime = Field(default_factory=utcnow)
    decided_by: str | None = None
    decided_at: datetime | None = None
    decision_note: str | None = None


class AuditEvent(SQLModel, table=True):
    __tablename__ = "audit_events"
    id: int | None = Field(default=None, primary_key=True)
    pack_id: str | None = Field(default=None, index=True)
    ts: datetime = Field(default_factory=utcnow)
    user: str = "coordinator"
    action: str
    target: str | None = None  # e.g. a file name, finding id or draft id
    details: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
