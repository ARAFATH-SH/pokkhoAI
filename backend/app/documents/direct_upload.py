"""Direct-to-storage uploads: the browser PUTs the file to object storage, the backend only checks it.

1. POST .../documents/upload-intent  validates the request (access, size, type, case limits) and reserves a
   'pending_upload' document and its object key; returns a presigned PUT URL (valid 10 minutes).
2. The browser PUTs the file to that URL. The session cookie never leaves our servers.
3. POST .../documents/{id}/finalize  checks the stored object (real size, sha256, magic bytes, page count,
   per-case limits, duplicates in this case) and queues it for background processing. Any failure deletes
   the object and marks the document 'rejected' with a code the UI turns into a bn/en message.
Pending uploads that are never finalized are removed by the worker after an hour (app.jobs).
"""

import asyncio
import hashlib
import logging
import os
import tempfile
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Body, Depends, HTTPException, Path, Request, status

from app.auth.dependencies import LawyerDep, SessionFactoryDep, request_ip, require_same_origin
from app.auth.repository import write_audit_event
from app.cases.dependencies import CaseAccessDep, require_case_permission
from app.database import user_transaction
from app.documents import repository as repo
from app.documents.processing import ScannerNotConfigured, process_document, scan_status_for
from app.documents.router import NOT_CONFIGURED, _conflict, _writable_case
from app.documents.schemas import (
    DocumentResponse,
    UploadIntentRequest,
    UploadIntentResponse,
    UploadResponse,
)
from app.documents.storage import StorageNotConfigured, document_key, get_store
from app.documents.validation import ALLOWED_MIME_TYPES, DocumentRejected, validate_upload_file
from app.errors import problem_responses
from app.rag.text import nfc

logger = logging.getLogger("app.documents")

router = APIRouter(prefix="/api/v1/lawyer/cases/{case_id}/documents", tags=["case-documents"])


def _coded(status_code: int, code: str, message: str, **params: object) -> HTTPException:
    return HTTPException(status_code=status_code, detail={
        "code": code, "message": f"{code}: {message}", "params": {k: str(v) for k, v in params.items()}})


@router.post(
    "/upload-intent",
    summary="Start a direct-to-storage upload",
    description=(
        "Step 1 of 3. Checks case access, `can_upload`, the declared size (at most MAX_UPLOAD_MB), the content "
        "type and the case document limit, reserves a `pending_upload` document and returns a presigned PUT "
        "URL for exactly `cases/{case_id}/documents/{document_id}` that expires after 10 minutes. The browser "
        "PUTs the file there, then calls `finalize`. Object stores do not bind length or type into a "
        "presigned URL, so both are checked again at finalize."
    ),
    response_model=UploadIntentResponse,
    status_code=status.HTTP_201_CREATED,
    responses=problem_responses(401, 403, 404, 409, 413, 415, 422, 503),
    dependencies=[Depends(require_same_origin)],
)
async def upload_intent(
    request: Request,
    access: CaseAccessDep,
    user: LawyerDep,
    session_factory: SessionFactoryDep,
    payload: Annotated[UploadIntentRequest, Body(description="What the browser is about to upload")],
) -> UploadIntentResponse:
    require_case_permission(access, "can_upload")
    settings = request.app.state.settings
    if payload.size_bytes > settings.max_upload_bytes:
        raise _coded(413, "file_too_large", f"Files may be at most {settings.max_upload_mb} MB.")
    if payload.content_type not in ALLOWED_MIME_TYPES:
        raise _coded(415, "unsupported_type", "Only PDF, PNG, JPEG, and TIFF files are accepted.")
    try:
        scan_status = scan_status_for(settings)
        store = get_store(settings)
    except (ScannerNotConfigured, StorageNotConfigured) as error:
        raise HTTPException(status_code=NOT_CONFIGURED, detail=f"NOT_CONFIGURED: {error}") from error

    filename = payload.filename.strip()[:255] or "document"
    document_id = uuid4()
    key = document_key(access.case_id, document_id)
    async with user_transaction(session_factory, user.id) as session:
        organization_id = await _writable_case(session, access.case_id)
        await repo.lock_case_uploads(session, access.case_id)
        documents, _ = await repo.case_usage(session, access.case_id)
        if documents + 1 > settings.max_documents_per_case:
            raise _conflict("CASE_DOCUMENT_LIMIT", f"A case may hold at most {settings.max_documents_per_case} "
                            "documents.", max=settings.max_documents_per_case)
        await repo.insert_pending_document(session, {
            "id": document_id, "case_id": access.case_id, "organization_id": organization_id,
            "title": nfc((payload.title or filename).strip()) or filename, "original_filename": filename,
            "mime_type": payload.content_type, "size_bytes": payload.size_bytes, "storage_key": key,
            "scan_status": scan_status, "uploaded_by": user.id, "ttl": settings.upload_url_ttl_seconds,
        })
        await write_audit_event(
            session, action="document.upload_intent", actor_user_id=user.id, actor_role="lawyer",
            object_type="document", object_id=document_id, case_id=access.case_id,
            ip_address=request_ip(request), user_agent=request.headers.get("user-agent", "")[:512] or None,
            request_id=getattr(request.state, "request_id", None),
            details={"mime_type": payload.content_type, "size_bytes": payload.size_bytes})
        expires_at = await repo.pending_expiry(session, document_id)
    try:
        url = await asyncio.to_thread(store.presigned_put, key, settings.upload_url_ttl_seconds)
    except Exception as error:
        async with user_transaction(session_factory, user.id) as session:
            await repo.mark_rejected(session, document_id, "storage_unavailable")
        raise HTTPException(status_code=NOT_CONFIGURED, detail="Document storage is unavailable.") from error
    return UploadIntentResponse(
        document_id=document_id, upload_url=url, headers={"Content-Type": payload.content_type},
        expires_at=expires_at, max_bytes=settings.max_upload_bytes)


async def _reject(session_factory, store, user, request, access, pending_id: UUID, key: str, status_code: int,
                  code: str, message: str, **params: object) -> HTTPException:
    """Mark the document rejected, delete the object, and build the error to raise."""
    async with user_transaction(session_factory, user.id) as session:
        await repo.mark_rejected(session, pending_id, code)
        await write_audit_event(
            session, action="document.upload_rejected", actor_user_id=user.id, actor_role="lawyer",
            object_type="document", object_id=pending_id, case_id=access.case_id,
            ip_address=request_ip(request), user_agent=request.headers.get("user-agent", "")[:512] or None,
            request_id=getattr(request.state, "request_id", None), details={"reason": code})
    try:
        await asyncio.to_thread(store.delete, key)
    except Exception as error:  # the hourly cleanup will not find it again; log so it can be removed by hand
        logger.warning("document.object_delete_failed", extra={"event": "document.object_delete_failed",
                                                               "error_type": type(error).__name__})
    return _coded(status_code, code, message, **params)


@router.post(
    "/{document_id}/finalize",
    summary="Finish a direct-to-storage upload",
    description=(
        "Step 3 of 3. Reads the stored object (HEAD for its real size, then streams it to a temp file) and "
        "verifies size, sha256, magic bytes, page count (at most MAX_PDF_PAGES), the per-case page limit and "
        "duplicates in this case only, then queues background processing. On any failure the object is "
        "deleted and the document is `rejected`; the error carries a code (`file_too_large`, "
        "`unsupported_type`, `too_many_pages`, `DUPLICATE_DOCUMENT`, `UPLOAD_NOT_FOUND`, `UPLOAD_EXPIRED`, ...). "
        "Calling it again for an already finalized document returns that document."
    ),
    response_model=UploadResponse,
    responses=problem_responses(401, 403, 404, 409, 413, 415, 422, 503),
    dependencies=[Depends(require_same_origin)],
)
async def finalize_upload(
    request: Request,
    access: CaseAccessDep,
    user: LawyerDep,
    session_factory: SessionFactoryDep,
    document_id: Annotated[UUID, Path(description="The document id from upload-intent")],
) -> UploadResponse:
    require_case_permission(access, "can_upload")
    settings = request.app.state.settings
    try:
        store = get_store(settings)
    except StorageNotConfigured as error:
        raise HTTPException(status_code=NOT_CONFIGURED, detail=f"NOT_CONFIGURED: {error}") from error

    async with user_transaction(session_factory, user.id) as session:
        await _writable_case(session, access.case_id)
        pending = await repo.get_document_for_update(session, access.case_id, document_id)
    if pending is None:  # another case's id (or none) looks the same: the case filter is in the query
        raise HTTPException(status_code=404, detail="Document was not found.")
    if pending["processing_status"] == "rejected":
        raise _coded(409, "UPLOAD_REJECTED", "This upload was rejected; start a new upload.")
    if pending["processing_status"] != "pending_upload":  # finalize twice: the same document again
        async with user_transaction(session_factory, user.id) as session:
            document = await repo.get_document(session, access.case_id, document_id)
        return UploadResponse(document=DocumentResponse(**document), warnings=[])
    key = pending["storage_key"]

    def reject(status_code: int, code: str, message: str, **params: object):
        return _reject(session_factory, store, user, request, access, document_id, key, status_code, code,
                       message, **params)

    # 1 the object must exist, and be the size that was declared and allowed
    try:
        size = await asyncio.to_thread(store.stat_size, key)
    except Exception as error:
        raise HTTPException(status_code=NOT_CONFIGURED, detail="Document storage is unavailable.") from error
    if size is None:
        if pending["expired"]:
            raise await reject(410, "UPLOAD_EXPIRED", "The upload link expired before a file arrived.")
        raise _coded(409, "UPLOAD_NOT_FOUND", "No file has been uploaded for this document yet.")
    if size > settings.max_upload_bytes:
        raise await reject(413, "file_too_large", f"Files may be at most {settings.max_upload_mb} MB.")
    if size != pending["size_bytes"]:
        raise await reject(422, "size_mismatch", "The uploaded file is not the size that was announced.")

    # 2 stream it to disk once: hash, magic bytes, page count
    with tempfile.TemporaryDirectory(prefix="finalize-") as work_dir:
        path = os.path.join(work_dir, "object")
        try:
            await asyncio.to_thread(store.get_file, key, path)
            sha256 = await asyncio.to_thread(_sha256_file, path)
            upload = await asyncio.to_thread(validate_upload_file, path, settings.max_pdf_pages,
                                             settings.max_upload_bytes)
        except DocumentRejected as error:
            raise await reject(error.status_code, error.code, str(error)) from error
        except Exception as error:
            raise HTTPException(status_code=NOT_CONFIGURED, detail="Document storage is unavailable.") from error

    # 3 per-case rules under the case lock, then hand over to background processing
    async with user_transaction(session_factory, user.id) as session:
        await repo.lock_case_uploads(session, access.case_id)
        existing = await repo.find_duplicate(session, access.case_id, sha256)
        replacing = existing is not None and existing["processing_status"] in ("failed", "deleted")
        duplicate_of = existing if existing is not None and not replacing else None
        _, pages = await repo.case_usage(session, access.case_id, exclude_id=document_id)
        over_pages = not replacing and pages + upload.page_count > settings.max_case_pages
        if duplicate_of is None and not over_pages:
            if replacing:
                await repo.mark_rejected(session, document_id, "replaced_failed_document")
                await repo.point_failed_document_at(session, existing["id"], key, document_id)
                await repo.reset_for_reupload(session, existing["id"])
                final_id = existing["id"]
            else:
                await repo.finalize_pending(session, document_id, sha256=sha256, size_bytes=size,
                                            mime_type=upload.mime_type, page_count=upload.page_count)
                final_id = document_id
            await write_audit_event(
                session, action="document.uploaded", actor_user_id=user.id, actor_role="lawyer",
                object_type="document", object_id=final_id, case_id=access.case_id,
                ip_address=request_ip(request), user_agent=request.headers.get("user-agent", "")[:512] or None,
                request_id=getattr(request.state, "request_id", None),
                details={"mime_type": upload.mime_type, "size_bytes": size, "pages": upload.page_count,
                         "direct": True, "replaced_failed": replacing})
    if duplicate_of is not None:
        name = duplicate_of["title"] or duplicate_of["original_filename"]
        raise await reject(409, "DUPLICATE_DOCUMENT", f"This file is already in the case as \"{name}\".",
                           name=name, document_id=duplicate_of["id"])
    if over_pages:
        raise await reject(409, "CASE_PAGE_LIMIT", f"A case may hold at most {settings.max_case_pages} pages in "
                           f"total ({pages} used, this file has {upload.page_count}).",
                           max=settings.max_case_pages, used=pages, pages=upload.page_count)

    warnings: list[str] = []
    if settings.process_documents_inline:
        warnings = (await process_document(
            session_factory, document_id=final_id, case_id=access.case_id, acting_user_id=user.id,
            store=store, settings=settings)).warnings
    elif getattr(request.app.state, "job_wakeup", None) is not None:
        request.app.state.job_wakeup.set()
    async with user_transaction(session_factory, user.id) as session:
        document = await repo.get_document(session, access.case_id, final_id)
    return UploadResponse(document=DocumentResponse(**document), warnings=warnings)


def _sha256_file(path: str) -> bytes:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.digest()
