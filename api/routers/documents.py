from fastapi import APIRouter, Depends, HTTPException, Response, UploadFile
from sqlmodel import Session

from api import repository as repo
from api.db import get_session
from api.deps import check_pdf, current_user, pack_or_404
from api.models import Document, Pack
from api.pipeline import ingest, version_out
from api.storage import get_storage

router = APIRouter(tags=["documents"])


def document_or_404(file_name: str, pack: Pack = Depends(pack_or_404), session: Session = Depends(get_session)) -> Document:
    document = repo.get_document(session, pack.id, file_name)
    if document is None:
        raise HTTPException(404, f"No document {file_name!r} in pack {pack.id!r}")
    return document


@router.post("/packs/{pack_id}/documents", status_code=201)
def upload_documents(
    file: list[UploadFile],
    pack: Pack = Depends(pack_or_404),
    session: Session = Depends(get_session),
    user: str = Depends(current_user),
):
    """Upload one or more new files (repeat the `file` field): each stored as version 1 and read,
    then the checks run once for the whole pack. If any file is rejected, none are stored."""
    uploads = []
    for upload in file:
        data = upload.file.read()
        file_name = check_pdf(upload.filename, data)
        if file_name in (name for name, _, _ in uploads):
            raise HTTPException(422, f"{file_name!r} appears twice in this upload")
        if repo.get_document(session, pack.id, file_name):
            raise HTTPException(409, f"{file_name!r} is already in the pack; use PUT to replace it")
        uploads.append((file_name, data, None))
    return ingest(session, pack, uploads, user)


@router.put("/packs/{pack_id}/documents/{file_name}")
def replace_document(
    file: UploadFile,
    pack: Pack = Depends(pack_or_404),
    document: Document = Depends(document_or_404),
    session: Session = Depends(get_session),
    user: str = Depends(current_user),
):
    """Replace a file: stored as a new version (old versions are kept), and only this file is read again."""
    data = file.file.read()
    check_pdf(file.filename, data)  # the document keeps its name in the pack, whatever the upload is called
    result = ingest(session, pack, [(document.file_name, data, document)], user)
    return {**result["documents"][0], "changes": result["changes"]}


@router.get("/packs/{pack_id}/documents/{file_name}/versions")
def list_versions(document: Document = Depends(document_or_404), session: Session = Depends(get_session)):
    return [version_out(v, repo.get_extraction(session, v.id)) for v in repo.list_versions(session, document.id)]


@router.get("/packs/{pack_id}/documents/{file_name}/file")
def download_file(version: int | None = None, document: Document = Depends(document_or_404), session: Session = Depends(get_session)):
    """The stored PDF: the latest version, or ?version=n."""
    row = repo.get_version(session, document.id, document.latest_version if version is None else version)
    if row is None:
        raise HTTPException(404, f"{document.file_name!r} has no version {version}")
    return Response(
        get_storage().read(row.storage_key),
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{document.file_name}"'},
    )
