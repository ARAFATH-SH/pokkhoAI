"""Cancel and resume background work on one document: fact extraction and OCR/processing.

Cancel is cooperative. A running job is set to 'cancelling'; the worker looks at the flag between
chunks (extraction) or pages (OCR), finishes what it began, stores it whole and marks the job
'cancelled'. A paused (AI limit) or still queued job has no worker holding it and is cancelled at
once. Facts from finished chunks stay as drafts; confirmed facts are never touched. A cancel that no
worker finishes (restart) is settled by app.settle_cancelling. Both calls are idempotent.
"""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.auth.repository import write_audit_event
from app.database import user_transaction
from app.documents import repository as docs
from app.facts import repository as repo
from app.facts.extractor import PageInput
from app.facts.service import FactError, document_content_hash


@dataclass
class CancelOutcome:
    extraction_state: str | None
    processing_state: str | None
    already: bool
    run_id: UUID | None


@dataclass
class ResumeOutcome:
    kind: str  # "extraction" | "processing"
    extraction_id: UUID | None = None


async def _audit(session, *, action, user_id, case_id, object_type, object_id, ip, agent, request_id, details):
    await write_audit_event(
        session, action=action, actor_user_id=user_id, actor_role="lawyer", object_type=object_type,
        object_id=object_id, case_id=case_id, ip_address=ip, user_agent=agent, request_id=request_id,
        details=details)


async def cancel_document_work(
    session_factory: async_sessionmaker[AsyncSession], *, case_id: UUID, document_id: UUID, user_id: UUID,
    ip: str | None, agent: str | None, request_id: str | None,
) -> CancelOutcome:
    async with user_transaction(session_factory, user_id) as session:
        document = await docs.lock_document(session, case_id, document_id)
        if document is None:
            raise FactError(404, "Document was not found.")
        extraction = await repo.newest_extraction(session, case_id, document_id, lock=True)
        meta = {"user_id": user_id, "case_id": case_id, "ip": ip, "agent": agent, "request_id": request_id}
        changed = already = False
        extraction_state = processing_state = None
        run_id = extraction["run_id"] if extraction else None

        if extraction is not None:
            status = extraction["status"]
            if status == "running":
                await repo.request_cancel(session, extraction["id"], user_id)
                extraction_state, changed = "cancelling", True
                await _audit(session, action="facts.extraction_cancel_requested", object_type="ai_run",
                             object_id=run_id, details={"chunks_done": extraction["chunks_done"],
                                                        "chunks_total": extraction["chunks_total"]}, **meta)
            elif status == "paused_quota":
                await repo.cancel_paused(session, extraction["id"], user_id, run_id)
                extraction_state, changed = "cancelled", True
                await _audit(session, action="facts.extraction_cancelled", object_type="ai_run", object_id=run_id,
                             details={"while": "paused_quota", "chunks_done": extraction["chunks_done"]}, **meta)
            elif status in ("cancelling", "cancelled"):
                extraction_state, already = status, True

        status = document["processing_status"]
        if status == "queued":
            await docs.set_cancel_state(session, document_id, "cancelled", user_id)
            processing_state, changed = "cancelled", True
            await _audit(session, action="document.processing_cancelled", object_type="document",
                         object_id=document_id, details={"while": "queued"}, **meta)
        elif status == "processing":
            await docs.set_cancel_state(session, document_id, "cancelling", user_id)
            processing_state, changed = "cancelling", True
            await _audit(session, action="document.processing_cancel_requested", object_type="document",
                         object_id=document_id, details={}, **meta)
        elif status in ("cancelling", "cancelled"):
            processing_state, already = status, True

        if not changed and not already:
            raise FactError(409, "NOTHING_TO_CANCEL: Nothing is running for this document; "
                                 "its extraction and processing have already finished.")
    return CancelOutcome(extraction_state, processing_state, already and not changed, run_id)


async def resume_document_work(
    session_factory: async_sessionmaker[AsyncSession], *, case_id: UUID, document_id: UUID, user_id: UUID,
    ip: str | None, agent: str | None, request_id: str | None,
) -> ResumeOutcome:
    """Continue a cancelled OCR job from the next missing page, or a cancelled extraction from its last chunk."""
    async with user_transaction(session_factory, user_id) as session:
        document = await docs.lock_document(session, case_id, document_id)
        if document is None:
            raise FactError(404, "Document was not found.")
        meta = {"user_id": user_id, "case_id": case_id, "ip": ip, "agent": agent, "request_id": request_id}
        if document["processing_status"] == "cancelled":
            await docs.reopen_cancelled_document(session, document_id)
            await _audit(session, action="document.processing_resumed", object_type="document",
                         object_id=document_id, details={}, **meta)
            return ResumeOutcome("processing")
        extraction = await repo.newest_extraction(session, case_id, document_id, lock=True)
        if extraction is None or extraction["status"] != "cancelled":
            if document["processing_status"] == "cancelling" or (
                    extraction is not None and extraction["status"] in ("running", "cancelling", "paused_quota")):
                raise FactError(409, "EXTRACTION_IN_PROGRESS: Work on this document is still running or stopping.")
            raise FactError(409, "NOTHING_TO_RESUME: This document has no cancelled extraction to resume.")
        rows = await docs.current_pages(session, case_id, [document_id])
        pages = [PageInput(r["id"], r["document_id"], r["page_no"], r["version"], r["text"])
                 for r in rows if r["text"].strip()]
        if not pages or bytes(extraction["content_hash"]) != document_content_hash(pages):
            raise FactError(409, "EXTRACTION_OUTDATED: The document changed since it was cancelled; "
                                 "use Re-extract to start again.")
        await repo.reopen_cancelled(session, extraction["id"], extraction["run_id"])
        await _audit(session, action="facts.extraction_resumed", object_type="ai_run",
                     object_id=extraction["run_id"],
                     details={"chunks_done": extraction["chunks_done"], "chunks_total": extraction["chunks_total"]},
                     **meta)
    return ResumeOutcome("extraction", extraction["id"])
