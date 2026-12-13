from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Body, File, Form, HTTPException, Path, Request, UploadFile, status

from app.auth.dependencies import require_same_origin, LawyerDep, SessionFactoryDep, UserSessionDep, request_ip
from app.auth.repository import write_audit_event
import asyncio
import tempfile

from app.cases.dependencies import CaseAccessDep, CaseAccessShortDep, require_case_permission
from app.database import user_transaction
from app.documents import repository as repo
from app.documents.processing import ScannerNotConfigured, process_document, scan_status_for
from app.documents.schemas import (
    DocumentResponse,
    PageCorrectionRequest,
    PageResponse,
    PageVersion,
    RetryPagesRequest,
    UploadResponse,
)
from app.documents.storage import StorageNotConfigured, document_key, get_store
from app.documents.upload_stream import spool_upload
from app.documents.validation import DocumentRejected, validate_upload_file
from app.errors import problem_responses
from app.rag.text import nfc

router = APIRouter(prefix="/api/v1/lawyer/cases/{case_id}/documents", tags=["case-documents"])

NOT_CONFIGURED = status.HTTP_503_SERVICE_UNAVAILABLE


async def _writable_case(session, case_id: UUID) -> UUID:
    found = await repo.case_status(session, case_id)
    if found is None:
        raise HTTPException(status_code=404, detail="Case was not found.")
    if found[0] == "closed":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Closed cases are read-only.")
    return found[1]


@router.post(
    "",
    summary="Upload and process a case document",
    description=(
        "Accepts a PDF, PNG, JPEG, or TIFF of at most MAX_UPLOAD_MB (default 100 MB) and MAX_PDF_PAGES "
        "(default 1,000) pages; larger files are refused with a clear message. The file is streamed to disk "
        "while it is hashed (never held in memory), checked in this order: declared size, running byte "
        "count, page count from the PDF header. A case may hold MAX_DOCUMENTS_PER_CASE (100) documents and "
        "MAX_CASE_PAGES (10,000) pages in total; both limits are checked under a per-case lock so parallel "
        "uploads cannot exceed them (409). The type is checked by magic "
        "bytes; password-protected PDFs and oversized images are refused. The original is stored in object "
        "storage under cases/{case_id}/documents/{document_id} and the call returns 201 at once with "
        "processing_status `queued`: a background worker then reads the pages one at a time (the PDF text "
        "layer where present, Tesseract ben+eng for scanned pages) and commits each page with progress "
        "(`pages_done` / `pages_total`). A restart resumes at the last finished page; pages that cannot be "
        "read are listed in `failed_pages` and can be retried. Without a malware scanner, development "
        "processes the file with "
        "scan_status 'not_configured' and a warning; production refuses with NOT_CONFIGURED. "
        "Duplicate files in the same case are refused. Requires an active lawyer membership in an "
        "open case."
    ),
    response_model=UploadResponse,
    status_code=status.HTTP_201_CREATED,
    responses=problem_responses(401, 403, 404, 409, 413, 415, 422, 503),
    dependencies=[Depends(require_same_origin)],
)
async def upload_document(
    request: Request,
    access: CaseAccessShortDep,
    user: LawyerDep,
    session_factory: SessionFactoryDep,
    file: Annotated[UploadFile, File(description="The document file")],
    title: Annotated[str | None, Form(max_length=300, description="Display title; defaults to the filename")] = None,
) -> UploadResponse:
    require_case_permission(access, "can_upload")
    settings = request.app.state.settings
    try:
        scan_status = scan_status_for(settings)
        store = get_store(settings)
    except (ScannerNotConfigured, StorageNotConfigured) as error:
        raise HTTPException(status_code=NOT_CONFIGURED, detail=f"NOT_CONFIGURED: {error}") from error

    filename = (file.filename or "document").strip()[:255] or "document"
    document_id = uuid4()
    key = document_key(access.case_id, document_id)
    with tempfile.TemporaryDirectory(prefix="upload-") as work_dir:
        try:
            # 1 declared size, 2 streamed byte count while hashing, 3 page count from the header
            spooled = await spool_upload(file, work_dir, settings.max_upload_bytes)
            upload = await asyncio.to_thread(
                validate_upload_file, spooled.path, settings.max_pdf_pages, settings.max_upload_bytes)
        except DocumentRejected as error:
            raise HTTPException(status_code=error.status_code, detail=f"{error.code}: {error}") from error

        async with user_transaction(session_factory, user.id) as session:
            organization_id = await _writable_case(session, access.case_id)
            # 4 per-case limits, counted and inserted under one lock so parallel uploads cannot pass them
            await repo.lock_case_uploads(session, access.case_id)
            if await repo.find_by_sha(session, access.case_id, spooled.sha256):
                raise HTTPException(status_code=409, detail="This file is already in the case.")
            documents, pages = await repo.case_usage(session, access.case_id)
            if documents + 1 > settings.max_documents_per_case:
                raise HTTPException(
                    status_code=409,
                    detail=f"case_document_limit: A case may hold at most {settings.max_documents_per_case} "
                           "documents.")
            if pages + upload.page_count > settings.max_case_pages:
                raise HTTPException(
                    status_code=409,
                    detail=f"case_page_limit: A case may hold at most {settings.max_case_pages} pages in total "
                           f"({pages} used, this file has {upload.page_count}).")
            await repo.insert_document(session, {
                "id": document_id, "case_id": access.case_id, "organization_id": organization_id,
                "title": nfc((title or filename).strip()) or filename, "original_filename": filename,
                "mime_type": upload.mime_type, "size_bytes": spooled.size, "sha256": spooled.sha256,
                "storage_key": key, "page_count": upload.page_count, "scan_status": scan_status,
                "uploaded_by": user.id,
            })
            await write_audit_event(
                session, action="document.uploaded", actor_user_id=user.id, actor_role="lawyer",
                object_type="document", object_id=document_id, case_id=access.case_id,
                ip_address=request_ip(request), user_agent=request.headers.get("user-agent", "")[:512] or None,
                request_id=getattr(request.state, "request_id", None),
                details={"mime_type": upload.mime_type, "size_bytes": spooled.size, "scan_status": scan_status,
                         "pages": upload.page_count},
            )

        try:
            if hasattr(store, "put_file"):
                await asyncio.to_thread(store.put_file, key, spooled.path, upload.mime_type)
            else:
                with open(spooled.path, "rb") as handle:
                    await asyncio.to_thread(store.put, key, handle.read(), upload.mime_type)
        except Exception as error:
            async with user_transaction(session_factory, user.id) as session:
                await repo.set_processing_state(session, document_id, processing_status="failed",
                                                processing_error="storage_error")
            raise HTTPException(status_code=NOT_CONFIGURED, detail="Document storage is unavailable.") from error

    warnings: list[str] = []
    if settings.process_documents_inline:  # tests and scripts: process inside this request
        warnings = (await process_document(
            session_factory, document_id=document_id, case_id=access.case_id,
            acting_user_id=user.id, store=store, settings=settings)).warnings
    else:  # servers: the background worker picks it up
        wake = getattr(request.app.state, "job_wakeup", None)
        if wake is not None:
            wake.set()
    async with user_transaction(session_factory, user.id) as session:
        document = await repo.get_document(session, access.case_id, document_id)
    return UploadResponse(document=DocumentResponse(**document), warnings=warnings)


@router.get(
    "",
    summary="List case documents",
    description="Lists the case's documents with processing status. Lawyer case members only.",
    response_model=list[DocumentResponse],
    responses=problem_responses(401, 403, 404),
)
async def list_case_documents(access: CaseAccessDep, session: UserSessionDep) -> list[DocumentResponse]:
    return [DocumentResponse(**d) for d in await repo.list_documents(session, access.case_id)]


@router.get(
    "/{document_id}",
    summary="Get a case document",
    description="Returns one document's metadata and processing status.",
    response_model=DocumentResponse,
    responses=problem_responses(401, 403, 404),
)
async def get_case_document(
    access: CaseAccessDep,
    session: UserSessionDep,
    document_id: Annotated[UUID, Path(description="Document ID")],
) -> DocumentResponse:
    document = await repo.get_document(session, access.case_id, document_id)
    if document is None or document["processing_status"] == "deleted":
        raise HTTPException(status_code=404, detail="Document was not found.")
    return DocumentResponse(**document)


@router.post(
    "/{document_id}/retry-pages",
    summary="Retry the pages that failed",
    description=(
        "Queues the document again so the worker reads only the pages listed in `failed_pages` (or the "
        "given subset); pages already stored are not read again. 409 when nothing failed or the document "
        "is still being processed."
    ),
    response_model=DocumentResponse,
    responses=problem_responses(401, 403, 404, 409, 422),
    dependencies=[Depends(require_same_origin)],
)
async def retry_failed_pages(
    request: Request,
    access: CaseAccessDep,
    user: LawyerDep,
    session_factory: SessionFactoryDep,
    document_id: Annotated[UUID, Path(description="Document ID")],
    payload: Annotated[RetryPagesRequest, Body(description="Pages to retry")] = RetryPagesRequest(),
) -> DocumentResponse:
    require_case_permission(access, "can_upload")
    settings = request.app.state.settings
    async with user_transaction(session_factory, user.id) as session:
        await _writable_case(session, access.case_id)
        document = await repo.get_document(session, access.case_id, document_id)
        if document is None:
            raise HTTPException(status_code=404, detail="Document was not found.")
        failed = list(document["failed_pages"] or [])
        if document["processing_status"] in ("queued", "processing"):
            raise HTTPException(status_code=409, detail="The document is still being processed.")
        if not failed:
            raise HTTPException(status_code=409, detail="No failed pages to retry.")
        chosen = set(payload.pages) if payload.pages is not None else set(failed)
        if not chosen <= set(failed):
            raise HTTPException(status_code=422, detail="Only pages listed in failed_pages can be retried.")
        await repo.queue_for_retry(session, document_id, sorted(set(failed) - chosen))
        await write_audit_event(
            session, action="document.pages_retry_requested", actor_user_id=user.id, actor_role="lawyer",
            object_type="document", object_id=document_id, case_id=access.case_id, ip_address=request_ip(request),
            user_agent=request.headers.get("user-agent", "")[:512] or None,
            request_id=getattr(request.state, "request_id", None), details={"pages": sorted(chosen)},
        )
    if settings.process_documents_inline:
        await process_document(session_factory, document_id=document_id, case_id=access.case_id,
                               acting_user_id=user.id, store=get_store(settings), settings=settings)
    elif getattr(request.app.state, "job_wakeup", None) is not None:
        request.app.state.job_wakeup.set()
    async with user_transaction(session_factory, user.id) as session:
        document = await repo.get_document(session, access.case_id, document_id)
    return DocumentResponse(**document)


@router.get(
    "/{document_id}/pages/{page_no}",
    summary="Get a page with its version history",
    description="Returns the current text of a page and every earlier version (newest first).",
    response_model=PageResponse,
    responses=problem_responses(401, 403, 404),
)
async def get_page(
    access: CaseAccessDep,
    session: UserSessionDep,
    document_id: Annotated[UUID, Path(description="Document ID")],
    page_no: Annotated[int, Path(ge=1, description="1-based page number")],
) -> PageResponse:
    versions = await repo.page_versions(session, access.case_id, document_id, page_no)
    current = next((v for v in versions if v["is_current"]), None)
    if current is None:
        raise HTTPException(status_code=404, detail="Page was not found.")
    return PageResponse(document_id=document_id, page_no=page_no, current=PageVersion(**current),
                        history=[PageVersion(**v) for v in versions])


@router.post(
    "/{document_id}/pages/{page_no}/versions",
    summary="Correct a page's text",
    description=(
        "Stores a lawyer correction as a new page version (source_method 'lawyer_edit'); the earlier "
        "version is kept. Facts keep pointing at the page version they were extracted from."
    ),
    response_model=PageResponse,
    status_code=status.HTTP_201_CREATED,
    responses=problem_responses(401, 403, 404, 409, 422),
    dependencies=[Depends(require_same_origin)],
)
async def correct_page(
    request: Request,
    access: CaseAccessDep,
    user: LawyerDep,
    session: UserSessionDep,
    document_id: Annotated[UUID, Path(description="Document ID")],
    page_no: Annotated[int, Path(ge=1, description="1-based page number")],
    payload: Annotated[PageCorrectionRequest, Body(description="Corrected text")],
) -> PageResponse:
    require_case_permission(access, "can_upload")
    organization_id = await _writable_case(session, access.case_id)
    versions = await repo.page_versions(session, access.case_id, document_id, page_no)
    current = next((v for v in versions if v["is_current"]), None)
    if current is None:
        raise HTTPException(status_code=404, detail="Page was not found.")
    from app.documents.extraction import detect_language

    corrected = nfc(payload.text).strip()
    await repo.retire_page(session, current["id"])
    new_id = await repo.insert_page(session, {
        "document_id": document_id, "case_id": access.case_id, "organization_id": organization_id,
        "page_no": page_no, "version": current["version"] + 1, "text": corrected,
        "source_method": "lawyer_edit", "ocr_engine": None, "ocr_confidence": None,
        "quality_flag": "ok", "language": detect_language(corrected), "edited_by": user.id,
        "supersedes_id": current["id"],
    })
    await write_audit_event(
        session, action="document.page_corrected", actor_user_id=user.id, actor_role="lawyer",
        object_type="extracted_page", object_id=new_id, case_id=access.case_id,
        ip_address=request_ip(request), user_agent=request.headers.get("user-agent", "")[:512] or None,
        request_id=getattr(request.state, "request_id", None),
        details={"document_id": str(document_id), "page_no": page_no, "version": current["version"] + 1},
    )
    versions = await repo.page_versions(session, access.case_id, document_id, page_no)
    return PageResponse(document_id=document_id, page_no=page_no,
                        current=PageVersion(**next(v for v in versions if v["is_current"])),
                        history=[PageVersion(**v) for v in versions])
