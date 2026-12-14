"""In-process background worker: one asyncio task, jobs persisted in PostgreSQL.

Two job kinds, both claimed with SECURITY DEFINER queue functions (FOR UPDATE SKIP LOCKED):
  * documents queued for OCR       -> app.documents.processing.process_document
  * fact extractions in 'running'  -> app.facts.service.execute_extraction
A job whose heartbeat is older than JOB_LEASE_SECONDS (crash, redeploy) is taken over and resumes at
its last finished page or chunk, because every page and chunk commits its own progress. The same two
entry points can be called from an ARQ worker later (DOCS/TRD.md); nothing here is specific to asyncio.
"""

import asyncio
import logging
import time
from datetime import UTC, datetime

from app.admin.storage import check_database_size
from app.ai.llm import LLMNotConfigured
from app.config import Settings
from app.database import user_transaction
from app.documents import repository as docs
from app.documents.processing import ScannerNotConfigured, describe_error, process_document
from app.documents.storage import StorageNotConfigured, get_store
from app.facts import repository as facts_repo
from app.facts import service as facts
from app.facts.factory import build_extractor
from app.priorities.digest import digest_tick

logger = logging.getLogger("app.jobs")


async def _claim(session_factory, claim) -> dict | None:
    async with session_factory() as session:
        row = await claim(session)
        await session.commit()
        return row


async def _sweep_objects_occasionally(app, settings: Settings) -> None:
    if time.monotonic() < getattr(app.state, "next_object_sweep", 0.0):
        return
    app.state.next_object_sweep = time.monotonic() + 300
    try:
        await sweep_deleted_objects(app, settings)
    except Exception as error:  # storage not configured or down: tried again in five minutes
        logger.warning("document.object_sweep_failed", extra={"event": "document.object_sweep_failed",
                                                              "error_type": type(error).__name__})


async def settle_cancels(app, settings: Settings) -> None:
    async with app.state.session_factory() as session:
        settled = await docs.settle_cancelling(session, settings.job_lease_seconds)
        await session.commit()
    if settled:
        logger.info("job.cancels_settled", extra={"event": "job.cancels_settled", "count": settled})


async def sweep_deleted_objects(app, settings: Settings) -> int:
    """Remove the stored object of deleted documents whose removal failed (or never ran)."""
    async with app.state.session_factory() as session:
        pending = await docs.pending_storage_deletions(session, 20)
    if not pending:
        return 0
    store = get_store(settings)
    removed = 0
    for row in pending:
        try:
            await asyncio.to_thread(store.delete, row["storage_key"])
        except Exception as error:
            logger.warning("document.object_delete_failed", extra={
                "event": "document.object_delete_failed", "document_id": str(row["id"]),
                "error_type": type(error).__name__})
            continue
        async with app.state.session_factory() as session:
            await docs.mark_storage_deleted(session, row["id"])
            await session.commit()
        removed += 1
    return removed


async def run_next_job(app) -> bool:
    """Run one pending job; False when the queue is empty."""
    settings: Settings = app.state.settings
    factory = app.state.session_factory
    await settle_cancels(app, settings)
    await _sweep_objects_occasionally(app, settings)
    job = await _claim(factory, lambda s: docs.claim_next_document(s, settings.job_lease_seconds))
    if job is not None:
        await _run_document(app, settings, factory, job)
        return True
    job = await _claim(factory, lambda s: docs.claim_next_extraction(s, settings.job_lease_seconds))
    if job is not None:
        await _run_extraction(app, settings, factory, job)
        return True
    return False


async def _run_document(app, settings: Settings, factory, job: dict) -> None:
    try:
        await process_document(
            factory, document_id=job["id"], case_id=job["case_id"], acting_user_id=job["uploaded_by"],
            store=get_store(settings), settings=settings)
    except (ScannerNotConfigured, StorageNotConfigured, LookupError) as error:
        logger.warning("job.document_refused", extra={
            "event": "job.document_refused", "document_id": str(job["id"]),
            "error_type": type(error).__name__, "error_detail": describe_error(error)})
        await _fail_document(factory, job, describe_error(error))
    except Exception as error:  # anything else (database, programming error): the document must not stay 'processing'
        logger.error("job.document_crashed", extra={
            "event": "job.document_crashed", "document_id": str(job["id"]),
            "error_type": type(error).__name__, "error_detail": describe_error(error)}, exc_info=error)
        await _fail_document(factory, job, describe_error(error))


async def _fail_document(factory, job: dict, detail: str) -> None:
    async with user_transaction(factory, job["uploaded_by"]) as session:
        await docs.set_processing_state(session, job["id"], processing_status="failed",
                                        processing_error="extraction_error", processing_error_detail=detail)


async def _run_extraction(app, settings: Settings, factory, job: dict) -> None:
    try:
        extractor = build_extractor(app)
    except LLMNotConfigured:
        async with user_transaction(factory, job["requested_by"]) as session:
            await facts_repo.finish_extraction(session, job["id"], status="failed")
        return
    await facts.execute_extraction(
        factory, extraction_id=job["id"], user_id=job["requested_by"], extractor=extractor,
        chunk_pages=settings.extraction_chunk_pages, chunk_delay=settings.extraction_chunk_delay_seconds,
        quota_minutes=settings.quota_pause_minutes, settings=settings)


async def sweep_pending_uploads(app) -> int:
    """Uploads whose intent was never finalized are rejected and their objects deleted."""
    settings: Settings = app.state.settings
    async with app.state.session_factory() as session:
        expired = await docs.expire_pending_uploads(session, settings.pending_upload_ttl_minutes)
        await session.commit()
    if not expired:
        return 0
    store = get_store(settings)
    for row in expired:
        try:
            await asyncio.to_thread(store.delete, row["storage_key"])  # no object yet is fine (S3 delete is idempotent)
        except Exception as error:
            logger.warning("upload.cleanup_delete_failed", extra={"event": "upload.cleanup_delete_failed",
                                                                  "error_type": type(error).__name__})
    logger.info("upload.pending_expired", extra={"event": "upload.pending_expired", "count": len(expired)})
    return len(expired)


async def worker_loop(app) -> None:
    """Runs until cancelled. A failing job is logged and left for the lease to hand back."""
    settings: Settings = app.state.settings
    wakeup: asyncio.Event = app.state.job_wakeup
    next_storage_check = 0.0
    next_upload_sweep = 0.0
    while True:
        if time.monotonic() >= next_storage_check:  # storage guard: warn near the Neon limit
            next_storage_check = time.monotonic() + settings.storage_check_minutes * 60
            try:
                await check_database_size(app.state.session_factory, settings)
            except Exception as error:
                logger.warning("storage.check_failed", extra={"event": "storage.check_failed",
                                                              "error_type": type(error).__name__})
        try:  # daily in-app digest (08:00 Asia/Dhaka), once per day
            await digest_tick(app, datetime.now(UTC))
        except Exception as error:
            logger.warning("digest.tick_failed", extra={"event": "digest.tick_failed",
                                                        "error_type": type(error).__name__})
        if time.monotonic() >= next_upload_sweep:
            next_upload_sweep = time.monotonic() + 600
            try:
                await sweep_pending_uploads(app)
            except Exception as error:
                logger.warning("upload.sweep_failed", extra={"event": "upload.sweep_failed",
                                                             "error_type": type(error).__name__})
        try:
            if await run_next_job(app):
                continue
        except asyncio.CancelledError:
            raise
        except Exception as error:  # keep the worker alive; the job's lease expires and it is retried
            logger.error("job.failed", exc_info=settings.app_env == "test", extra={"event": "job.failed", "error_type": type(error).__name__})
            await asyncio.sleep(settings.worker_poll_seconds)
            continue
        try:
            await asyncio.wait_for(wakeup.wait(), timeout=settings.worker_poll_seconds)
        except TimeoutError:
            pass
        wakeup.clear()


def start_worker(app) -> asyncio.Task:
    return asyncio.create_task(worker_loop(app), name="job-worker")


async def stop_worker(task: asyncio.Task | None) -> None:
    if task is None:
        return
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass

