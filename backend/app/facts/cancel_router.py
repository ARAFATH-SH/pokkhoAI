"""Cancel / resume endpoints for a document's background work (fact extraction and OCR)."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Path, Request
from pydantic import BaseModel, Field

from app.ai.llm import LLMNotConfigured
from app.auth.dependencies import LawyerDep, SessionFactoryDep, request_ip, require_same_origin
from app.cases.dependencies import CaseAccessDep, require_case_permission
from app.database import user_transaction
from app.documents import repository as docs
from app.errors import problem_responses
from app.facts import cancel, service
from app.facts.factory import build_extractor

router = APIRouter(prefix="/api/v1/lawyer/cases/{case_id}/documents/{document_id}/extraction",
                   tags=["case-facts"])
DocumentIdPath = Annotated[UUID, Path(description="Document ID")]


class CancelResponse(BaseModel):
    document_id: UUID
    extraction_state: Literal["cancelling", "cancelled"] | None = Field(
        description="State of the fact extraction, when there is one to cancel")
    processing_state: Literal["cancelling", "cancelled"] | None = Field(
        description="State of the document's OCR/processing, when there is one to cancel")
    already_requested: bool = Field(description="True when the cancel had already been asked for (idempotent call)")


class ResumeResponse(BaseModel):
    document_id: UUID
    resumed: Literal["extraction", "processing"]


def _meta(request: Request) -> dict:
    return {"ip": request_ip(request), "agent": request.headers.get("user-agent", "")[:512] or None,
            "request_id": getattr(request.state, "request_id", None)}


async def _require_open_case(session_factory, user_id, case_id) -> None:
    async with user_transaction(session_factory, user_id) as session:
        found = await docs.case_status(session, case_id)
    if found is None:
        raise HTTPException(status_code=404, detail="Case was not found.")
    if found[0] == "closed":
        raise HTTPException(status_code=409, detail="Closed cases are read-only.")


@router.post(
    "/cancel",
    summary="Cancel extraction or processing of a document",
    description=(
        "Asks the worker to stop this document's running fact extraction and/or OCR. The job becomes "
        "`cancelling`, finishes the chunk or page it is on (never half-written), then becomes `cancelled` and "
        "its per-document lock is released. A paused (AI limit) or queued job is cancelled at once and will not "
        "resume by itself. Facts already found stay as drafts (`from_cancelled_extraction`); confirmed facts "
        "are never touched. Calling it again is safe (200, `already_requested`). When nothing is running the "
        "answer is 409 `NOTHING_TO_CANCEL`. Needs `can_run_ai`; audit-logged with who and when."
    ),
    response_model=CancelResponse,
    responses=problem_responses(401, 403, 404, 409),
    dependencies=[Depends(require_same_origin)],
)
async def cancel_extraction(
    request: Request, access: CaseAccessDep, user: LawyerDep, session_factory: SessionFactoryDep,
    document_id: DocumentIdPath,
) -> CancelResponse:
    require_case_permission(access, "can_run_ai")
    await _require_open_case(session_factory, user.id, access.case_id)
    try:
        outcome = await cancel.cancel_document_work(
            session_factory, case_id=access.case_id, document_id=document_id, user_id=user.id, **_meta(request))
    except service.FactError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error
    return CancelResponse(document_id=document_id, extraction_state=outcome.extraction_state,
                          processing_state=outcome.processing_state, already_requested=outcome.already)


@router.post(
    "/resume",
    summary="Resume a cancelled extraction or processing job",
    description=(
        "Continues a cancelled OCR job from the next page that has no text yet, or a cancelled extraction "
        "from its last finished chunk (nothing is read or stored twice). 409 `EXTRACTION_OUTDATED` when the "
        "document's pages changed since the cancel: use Re-extract (`POST /facts/extractions` with "
        "`replace_drafts`) to restart, which replaces only this document's unconfirmed drafts. "
        "Needs `can_run_ai`."
    ),
    response_model=ResumeResponse,
    responses=problem_responses(401, 403, 404, 409, 503),
    dependencies=[Depends(require_same_origin)],
)
async def resume_extraction(
    request: Request, access: CaseAccessDep, user: LawyerDep, session_factory: SessionFactoryDep,
    document_id: DocumentIdPath,
) -> ResumeResponse:
    require_case_permission(access, "can_run_ai")
    await _require_open_case(session_factory, user.id, access.case_id)
    settings = request.app.state.settings
    extractor = None
    try:
        extractor = build_extractor(request.app)
    except LLMNotConfigured:
        pass  # only needed to resume an extraction; checked below
    try:
        outcome = await cancel.resume_document_work(
            session_factory, case_id=access.case_id, document_id=document_id, user_id=user.id, **_meta(request))
    except service.FactError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error
    if outcome.kind == "extraction" and settings.process_documents_inline:
        if extractor is None:
            raise HTTPException(status_code=503, detail="NOT_CONFIGURED: no AI provider configured.")
        await service.execute_extraction(
            session_factory, extraction_id=outcome.extraction_id, user_id=user.id, extractor=extractor,
            chunk_pages=settings.extraction_chunk_pages, chunk_delay=settings.extraction_chunk_delay_seconds,
            quota_minutes=settings.quota_pause_minutes, settings=settings)
    elif getattr(request.app.state, "job_wakeup", None) is not None:
        request.app.state.job_wakeup.set()
    return ResumeResponse(document_id=document_id, resumed=outcome.kind)
