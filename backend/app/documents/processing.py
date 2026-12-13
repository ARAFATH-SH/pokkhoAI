"""process_document(document_id): the single processing entry point.

Called by the in-process worker (app.jobs) or inline (tests, scripts); an ARQ worker can call
the same function later (DOCS/TRD.md). Pages are read one at a time: a text-layer page is taken
as is, a scanned page is rendered, OCRed and released, and each page is committed with its
progress (pages_done / pages_total, failed_pages) the moment it is done. A crash or restart
leaves the document 'processing'; the worker takes it over once its heartbeat is stale and this
function skips every page already stored, so it resumes at the last finished page. A page that
cannot be read is listed in failed_pages and retried on request instead of failing the document.
It runs as the uploading user, so RLS applies. Errors are stored as codes, never with document text.
"""

import asyncio
import logging
import os
import tempfile
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.auth.repository import write_audit_event
from app.config import Settings
from app.database import user_transaction
from app.documents import repository as repo
from app.documents.extraction import PageSource
from app.documents.storage import ObjectStore

def describe_error(error: BaseException) -> str:
    """Exception class and message for debugging. Messages of S3, OS, PDF and OCR errors name keys, paths
    and codes, not page text; the length is capped so nothing large is ever stored."""
    message = " ".join(str(error).split())[:400]
    return f"{type(error).__name__}: {message}" if message else type(error).__name__


def _fetch_to_file(store: ObjectStore, key: str, path: str) -> None:
    if hasattr(store, "get_file"):
        store.get_file(key, path)
    else:  # simple stores (tests) only offer get()
        with open(path, "wb") as handle:
            handle.write(store.get(key))


_extraction_slots: dict[tuple[int, int], asyncio.Semaphore] = {}


def extraction_slots(limit: int) -> asyncio.Semaphore:
    """Process-wide limit on concurrent extractions (page rendering + Tesseract use the most RAM)."""
    # One semaphore per event loop: a semaphore must not be shared between loops (several apps in tests).
    key = (id(asyncio.get_running_loop()), limit)
    return _extraction_slots.setdefault(key, asyncio.Semaphore(limit))

logger = logging.getLogger("app.documents")


class ScannerNotConfigured(RuntimeError):
    """No malware scanner configured; production must refuse uploads and processing."""


def scan_status_for(settings: Settings) -> str:
    """Scan result for a new upload. Only 'not_configured' exists until ClamAV is wired."""
    if settings.malware_scanner == "none":
        if settings.app_env == "production":
            raise ScannerNotConfigured("A malware scanner is required in production")
        return "not_configured"
    raise ScannerNotConfigured(f"Unsupported scanner {settings.malware_scanner!r}")


@dataclass
class ProcessResult:
    document_id: UUID
    processing_status: str
    page_count: int = 0
    warnings: list[str] = field(default_factory=list)
    error: str | None = None


async def process_document(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    document_id: UUID,
    case_id: UUID,
    acting_user_id: UUID,
    store: ObjectStore,
    settings: Settings,
) -> ProcessResult:
    async with user_transaction(session_factory, acting_user_id) as session:
        document = await repo.get_document(session, case_id, document_id)
        if document is None:
            raise LookupError("document not found")
        if document["processing_status"] == "cancelling":  # cancelled before the first page began
            await repo.set_processing_state(session, document_id, processing_status="cancelled")
            await _audit_cancelled(session, acting_user_id, case_id, document_id, document["pages_done"])
            return ProcessResult(document_id, "cancelled", document["page_count"] or 0)
        if document["processing_status"] not in ("queued", "processing", "failed"):
            return ProcessResult(document_id, document["processing_status"], document["page_count"] or 0)
        if settings.app_env == "production" and document["scan_status"] != "clean":
            await repo.set_processing_state(session, document_id, processing_status="failed",
                                            processing_error="malware_scan_required")
            raise ScannerNotConfigured("Unscanned documents are not processed in production")
        await repo.set_processing_state(
            session, document_id, processing_status="processing", processing_error=None,
            processing_error_detail=None,
            processing_started_at=document["processing_started_at"] or datetime.now(UTC),
            processing_heartbeat_at=datetime.now(UTC))
        organization_id = (await repo.case_status(session, case_id))[1]
        stored = await repo.stored_page_numbers(session, document_id)

    failed: set[int] = set(document["failed_pages"] or [])
    try:
        # The original goes to a temp file (never into memory) and the pages are read from the file.
        work_dir = tempfile.TemporaryDirectory(prefix="doc-")
        path = os.path.join(work_dir.name, "original")
        await asyncio.to_thread(_fetch_to_file, store, document["storage_key"], path)
        async with extraction_slots(settings.extraction_max_concurrent):
            source = await asyncio.to_thread(
                lambda: PageSource(path, document["mime_type"], settings.ocr_languages, settings.ocr_dpi).__enter__())
            try:
                total = source.page_count
                async with user_transaction(session_factory, acting_user_id) as session:
                    await repo.set_processing_state(session, document_id, pages_total=total, page_count=total)
                for page_no in range(1, total + 1):
                    if page_no in stored or page_no in failed:
                        continue
                    async with user_transaction(session_factory, acting_user_id) as session:
                        current = await repo.document_status(session, document_id)
                        if current == "deleted":  # deleted while reading: stop, leave it deleted
                            return ProcessResult(document_id, "deleted", total)
                        stop = current == "cancelling"
                        if stop:  # asked to stop: the page that began was stored whole, this one never starts
                            await repo.set_processing_state(session, document_id, processing_status="cancelled",
                                                            processing_heartbeat_at=datetime.now(UTC))
                            await _audit_cancelled(session, acting_user_id, case_id, document_id,
                                                   len(stored) + len(failed))
                    if stop:
                        return ProcessResult(document_id, "cancelled", total)
                    began = time.monotonic()
                    try:
                        page = await asyncio.to_thread(source.extract, page_no)
                    except Exception as error:  # one bad page must not fail the document
                        logger.warning("document.page_failed", extra={
                            "event": "document.page_failed", "page_no": page_no,
                            "error_type": type(error).__name__})
                        failed.add(page_no)
                        async with user_transaction(session_factory, acting_user_id) as session:
                            await repo.record_page_done(session, document_id, len(stored) + len(failed),
                                                        sorted(failed))
                        continue
                    async with user_transaction(session_factory, acting_user_id) as session:
                        await repo.insert_page(session, {
                            "document_id": document_id, "case_id": case_id, "organization_id": organization_id,
                            "page_no": page.page_no, "version": 1, "text": page.text,
                            "source_method": page.source_method, "ocr_engine": page.ocr_engine,
                            "ocr_confidence": page.ocr_confidence, "quality_flag": page.quality_flag,
                            "language": page.language, "edited_by": None, "supersedes_id": None,
                        })
                        stored.add(page_no)
                        await repo.record_page_done(session, document_id, len(stored) + len(failed),
                                                    sorted(failed), time.monotonic() - began)
            finally:
                await asyncio.to_thread(source.__exit__, None, None, None)
                work_dir.cleanup()
    except Exception as error:
        detail = describe_error(error)
        logger.warning("document.processing_failed", extra={
            "event": "document.processing_failed", "document_id": str(document_id),
            "error_type": type(error).__name__, "error_detail": detail}, exc_info=error)
        async with user_transaction(session_factory, acting_user_id) as session:
            await repo.set_processing_state(session, document_id, processing_status="failed",
                                            processing_error="extraction_error",
                                            processing_error_detail=detail)
        return ProcessResult(document_id, "failed", error="extraction_error")

    return await _finish(session_factory, acting_user_id, case_id, document, total, sorted(failed))


async def _audit_cancelled(session, user_id: UUID, case_id: UUID, document_id: UUID, pages_done: int | None) -> None:
    await write_audit_event(
        session, action="document.processing_cancelled", actor_user_id=user_id, actor_role="lawyer",
        object_type="document", object_id=document_id, case_id=case_id, ip_address=None, user_agent=None,
        request_id=None, details={"pages_done": pages_done})


async def _finish(session_factory, acting_user_id, case_id, document, total, failed: list[int]) -> ProcessResult:
    document_id = document["id"]
    async with user_transaction(session_factory, acting_user_id) as session:
        if await repo.document_status(session, document_id) == "deleted":  # never revive a deleted document
            return ProcessResult(document_id, "deleted", total)
    async with user_transaction(session_factory, acting_user_id) as session:
        stats = await repo.page_stats(session, document_id)
        if stats["pages"] == 0:
            await repo.set_processing_state(session, document_id, processing_status="failed",
                                            processing_error="extraction_error")
            return ProcessResult(document_id, "failed", error="extraction_error")
        needs_review = bool(failed) or stats["needs_review"] > 0
        status = "needs_review" if needs_review else "ready"
        await repo.set_processing_state(
            session, document_id, processing_status=status, page_count=total, pages_total=total,
            processing_error="pages_failed" if failed else None, language=stats["language"],
            processed_at=datetime.now(UTC),
        )
        await write_audit_event(
            session, action="document.processed", actor_user_id=acting_user_id, actor_role="lawyer",
            object_type="document", object_id=document_id, case_id=case_id, ip_address=None,
            user_agent=None, request_id=None,
            details={"pages": stats["pages"], "status": status, "ocr_pages": stats["ocr_pages"],
                     "failed_pages": len(failed)},
        )
    warnings = []
    if document["scan_status"] == "not_configured":
        warnings.append("malware_scan_not_configured: file was not scanned (development only)")
    if stats["ocr_unavailable"]:
        warnings.append("ocr_not_configured: scanned pages have no text until Tesseract ben+eng is installed")
    return ProcessResult(document_id, status, stats["pages"], warnings)
