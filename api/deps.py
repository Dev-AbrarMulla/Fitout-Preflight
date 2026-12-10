"""Shared request helpers."""
import re

from fastapi import Depends, Header, HTTPException
from sqlmodel import Session

from api import repository as repo
from api.db import get_session
from api.models import Pack

_PDF_NAME = re.compile(r"[\w\-() ]+(\.[\w\-() ]+)*\.pdf", re.IGNORECASE)


def current_user(x_user: str = Header("coordinator", max_length=100)) -> str:
    """Who is acting, from the optional X-User header. Written on every audit event."""
    return x_user.strip() or "coordinator"


def pack_or_404(pack_id: str, session: Session = Depends(get_session)) -> Pack:
    pack = repo.get_pack(session, pack_id)
    if pack is None:
        raise HTTPException(404, f"Pack {pack_id!r} not found")
    return pack


def check_pdf(file_name: str | None, data: bytes) -> str:
    """Uploads become storage keys, so only plain PDF file names (no folders, no '..') are accepted."""
    if not file_name or file_name != file_name.strip() or not _PDF_NAME.fullmatch(file_name):
        raise HTTPException(422, f"File name must be a plain .pdf name without folders, got {file_name!r}")
    if not data.startswith(b"%PDF-"):
        raise HTTPException(422, f"{file_name!r} is not a PDF")
    return file_name
