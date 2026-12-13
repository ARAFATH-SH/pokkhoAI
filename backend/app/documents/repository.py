"""SQL for documents and extracted pages. Runs as app_user inside user_transaction (RLS)."""

from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

DOCUMENT_FIELDS = """
    d.id, d.case_id, d.title, d.original_filename, d.mime_type, d.size_bytes, d.storage_key,
    d.doc_type, d.language, d.page_count, d.scan_status, d.processing_status, d.processing_error,
    d.processing_error_detail,
    d.uploaded_by, d.uploaded_at, d.processing_started_at, d.processed_at,
    d.pages_total, d.pages_done, d.failed_pages, d.page_seconds
"""


async def case_status(session: AsyncSession, case_id: UUID) -> tuple[str, UUID] | None:
    row = (
        await session.execute(
            text("SELECT status, organization_id FROM public.cases WHERE id = :id"), {"id": case_id}
        )
    ).first()
    return (row[0], row[1]) if row else None


async def find_by_sha(session: AsyncSession, case_id: UUID, sha256: bytes) -> UUID | None:
    return await session.scalar(
        text("SELECT id FROM public.documents WHERE case_id = :c AND sha256 = :s AND deleted_at IS NULL"),
        {"c": case_id, "s": sha256},
    )


async def find_duplicate(session: AsyncSession, case_id: UUID, sha256: bytes) -> dict | None:
    """The document with this content in this case (never another case), with what is needed to decide."""
    row = (await session.execute(
        text("SELECT id, title, original_filename, processing_status, storage_key FROM public.documents "
             "WHERE case_id = :c AND sha256 = :s AND deleted_at IS NULL"),  # soft-deleted: the file may return
        {"c": case_id, "s": sha256})).mappings().first()
    return dict(row) if row else None


async def insert_pending_document(session: AsyncSession, values: dict[str, Any]) -> None:
    """An upload-intent: the row exists so the case limits and the object key are reserved; sha256 and the
    page count are filled in at finalize."""
    await session.execute(
        text(
            """
            INSERT INTO public.documents
              (id, case_id, organization_id, title, original_filename, mime_type, size_bytes,
               storage_key, scan_status, processing_status, uploaded_by, upload_expires_at)
            VALUES
              (:id, :case_id, :organization_id, :title, :original_filename, :mime_type, :size_bytes,
               :storage_key, :scan_status, 'pending_upload', :uploaded_by,
               now() + make_interval(secs => :ttl))
            """
        ),
        values,
    )


async def get_document_for_update(session: AsyncSession, case_id: UUID, document_id: UUID) -> dict | None:
    row = (await session.execute(
        text("SELECT id, title, original_filename, mime_type, size_bytes, storage_key, processing_status, "
             "uploaded_by, upload_expires_at, (upload_expires_at < now()) AS expired, scan_status "
             "FROM public.documents WHERE id = :d AND case_id = :c FOR UPDATE"),
        {"d": document_id, "c": case_id})).mappings().first()
    return dict(row) if row else None


async def pending_expiry(session: AsyncSession, document_id: UUID):
    return await session.scalar(text("SELECT upload_expires_at FROM public.documents WHERE id = :id"),
                                {"id": document_id})


async def mark_rejected(session: AsyncSession, document_id: UUID, code: str) -> None:
    await session.execute(
        text("UPDATE public.documents SET processing_status = 'rejected', rejection_code = :code, "
             "upload_expires_at = NULL WHERE id = :id"),
        {"code": code, "id": document_id},
    )


async def finalize_pending(session: AsyncSession, document_id: UUID, *, sha256: bytes, size_bytes: int,
                           mime_type: str, page_count: int) -> None:
    await session.execute(
        text("UPDATE public.documents SET sha256 = :sha, size_bytes = :size, mime_type = :mime, "
             "page_count = :pages, processing_status = 'queued', upload_expires_at = NULL, "
             "processing_error = NULL WHERE id = :id"),
        {"sha": sha256, "size": size_bytes, "mime": mime_type, "pages": page_count, "id": document_id},
    )


async def point_failed_document_at(session: AsyncSession, document_id: UUID, storage_key: str,
                                   release_document_id: UUID) -> None:
    """A failed document replaced by a newly uploaded copy keeps its id; it now reads the new object.

    storage_key is unique, so the pending row that held the key lets go of it first.
    """
    await session.execute(
        text("UPDATE public.documents SET storage_key = 'released/' || CAST(id AS text) WHERE id = :r"),
        {"r": release_document_id})
    await session.execute(
        text("UPDATE public.documents SET storage_key = :k WHERE id = :id"), {"k": storage_key, "id": document_id})


async def expire_pending_uploads(session: AsyncSession, older_than_minutes: int) -> list[dict]:
    rows = await session.execute(
        text("SELECT id, case_id, storage_key FROM app.expire_pending_uploads(make_interval(mins => :m))"),
        {"m": older_than_minutes})
    return [dict(r) for r in rows.mappings()]


async def reset_for_reupload(session: AsyncSession, document_id: UUID) -> None:
    """A failed document is replaced by the same file again: back to the queue, pages already read are kept."""
    await session.execute(
        text("UPDATE public.documents SET processing_status = 'queued', processing_error = NULL, "
             "failed_pages = '{}', processing_heartbeat_at = NULL, "
             "pages_done = (SELECT count(DISTINCT page_no) FROM public.extracted_pages WHERE document_id = :id) "
             "WHERE id = :id"),
        {"id": document_id},
    )


async def insert_document(session: AsyncSession, values: dict[str, Any]) -> None:
    await session.execute(
        text(
            """
            INSERT INTO public.documents
              (id, case_id, organization_id, title, original_filename, mime_type, size_bytes,
               sha256, storage_key, page_count, scan_status, processing_status, uploaded_by)
            VALUES
              (:id, :case_id, :organization_id, :title, :original_filename, :mime_type, :size_bytes,
               :sha256, :storage_key, :page_count, :scan_status, 'queued', :uploaded_by)
            """
        ),
        values,
    )


async def get_document(session: AsyncSession, case_id: UUID, document_id: UUID) -> dict | None:
    row = (
        await session.execute(
            text(f"SELECT {DOCUMENT_FIELDS} FROM public.documents d WHERE d.id = :d AND d.case_id = :c"),
            {"d": document_id, "c": case_id},
        )
    ).mappings().first()
    return dict(row) if row else None


async def list_documents(session: AsyncSession, case_id: UUID) -> list[dict]:
    rows = await session.execute(
        text(f"SELECT {DOCUMENT_FIELDS} FROM public.documents d WHERE d.case_id = :c AND d.deleted_at IS NULL "
             "AND d.processing_status NOT IN ('pending_upload','rejected','deleted') ORDER BY d.uploaded_at, d.id"),
        {"c": case_id},
    )
    return [dict(r) for r in rows.mappings()]


async def set_processing_state(session: AsyncSession, document_id: UUID, **fields: Any) -> None:
    allowed = {"processing_status", "processing_error", "page_count", "language", "processed_at",
               "processing_started_at", "pages_total", "pages_done", "failed_pages",
               "processing_heartbeat_at", "processing_error_detail"}
    assert set(fields) <= allowed, fields
    assignments = ", ".join(f"{k} = :{k}" for k in fields)
    await session.execute(
        text(f"UPDATE public.documents SET {assignments} WHERE id = :id"), {"id": document_id, **fields}
    )


async def soft_delete_document(session: AsyncSession, document_id: UUID, user_id: UUID) -> None:
    await session.execute(
        text("UPDATE public.documents SET processing_status = 'deleted', deleted_at = now(), deleted_by = :u "
             "WHERE id = :id AND deleted_at IS NULL"), {"u": user_id, "id": document_id})


async def revoke_client_shares(session: AsyncSession, case_id: UUID, document_id: UUID) -> int:
    result = await session.execute(
        text("UPDATE public.client_shared_documents SET revoked_at = now() "
             "WHERE case_id = :c AND document_id = :d AND revoked_at IS NULL"), {"c": case_id, "d": document_id})
    return result.rowcount


async def mark_storage_deleted(session: AsyncSession, document_id: UUID) -> None:
    await session.execute(text("SELECT app.mark_storage_deleted(:id)"), {"id": document_id})


async def pending_storage_deletions(session: AsyncSession, limit: int) -> list[dict]:
    rows = await session.execute(text("SELECT id, storage_key FROM app.pending_storage_deletions(:n)"), {"n": limit})
    return [dict(r) for r in rows.mappings()]


async def lock_document(session: AsyncSession, case_id: UUID, document_id: UUID) -> dict | None:
    row = (await session.execute(
        text("SELECT id, title, processing_status, uploaded_by FROM public.documents "
             "WHERE id = :d AND case_id = :c AND processing_status <> 'deleted' FOR UPDATE"),
        {"d": document_id, "c": case_id})).mappings().first()
    return dict(row) if row else None


async def set_cancel_state(session: AsyncSession, document_id: UUID, status: str, user_id: UUID | None) -> None:
    """queued -> cancelled at once; processing -> cancelling (the worker stops after the current page)."""
    await session.execute(
        text("UPDATE public.documents SET processing_status = :s, cancel_requested_at = now(), "
             "cancel_requested_by = :u, processing_heartbeat_at = now() WHERE id = :id"),
        {"s": status, "u": user_id, "id": document_id})


async def reopen_cancelled_document(session: AsyncSession, document_id: UUID) -> None:
    """Resume OCR: stored pages are kept; the worker continues with the missing ones."""
    await session.execute(
        text("UPDATE public.documents SET processing_status = 'queued', processing_error = NULL, "
             "processing_error_detail = NULL, processing_heartbeat_at = NULL, cancel_requested_at = NULL, "
             "cancel_requested_by = NULL WHERE id = :id AND processing_status = 'cancelled'"),
        {"id": document_id})


async def document_status(session: AsyncSession, document_id: UUID) -> str | None:
    return await session.scalar(text("SELECT processing_status FROM public.documents WHERE id = :id"),
                                {"id": document_id})


async def settle_cancelling(session: AsyncSession, lease_seconds: int) -> int:
    """Cancels that no live worker is finishing (restart, crash) become 'cancelled'."""
    return await session.scalar(text("SELECT app.settle_cancelling(make_interval(secs => :s))"),
                                {"s": lease_seconds})


async def count_pages(session: AsyncSession, document_id: UUID) -> int:
    return await session.scalar(
        text("SELECT count(*) FROM public.extracted_pages WHERE document_id = :d"), {"d": document_id}
    )


async def insert_page(session: AsyncSession, values: dict[str, Any]) -> UUID:
    return await session.scalar(
        text(
            """
            INSERT INTO public.extracted_pages
              (document_id, case_id, organization_id, page_no, version, is_current, text,
               source_method, ocr_engine, ocr_confidence, quality_flag, language, edited_by, supersedes_id)
            VALUES
              (:document_id, :case_id, :organization_id, :page_no, :version, true, :text,
               :source_method, :ocr_engine, :ocr_confidence, :quality_flag, :language, :edited_by, :supersedes_id)
            RETURNING id
            """
        ),
        values,
    )


PAGE_FIELDS = """
    p.id, p.document_id, p.page_no, p.version, p.is_current, p.text, p.source_method, p.ocr_engine,
    p.ocr_confidence, p.quality_flag, p.language, p.edited_by, p.supersedes_id, p.created_at
"""


async def page_versions(session: AsyncSession, case_id: UUID, document_id: UUID, page_no: int) -> list[dict]:
    rows = await session.execute(
        text(
            f"""
            SELECT {PAGE_FIELDS} FROM public.extracted_pages p
            WHERE p.case_id = :c AND p.document_id = :d AND p.page_no = :n
            ORDER BY p.version DESC
            """
        ),
        {"c": case_id, "d": document_id, "n": page_no},
    )
    return [dict(r) for r in rows.mappings()]


async def retire_page(session: AsyncSession, page_id: UUID) -> None:
    await session.execute(
        text("UPDATE public.extracted_pages SET is_current = false WHERE id = :id AND is_current"),
        {"id": page_id},
    )


async def current_pages(session: AsyncSession, case_id: UUID, document_ids: list[UUID] | None) -> list[dict]:
    rows = await session.execute(
        text(
            f"""
            SELECT {PAGE_FIELDS} FROM public.extracted_pages p
            JOIN public.documents d ON d.id = p.document_id AND d.case_id = p.case_id
            WHERE p.case_id = :c AND p.is_current
              AND d.processing_status IN ('ready', 'needs_review')
              AND (CAST(:ids AS uuid[]) IS NULL OR p.document_id = ANY(CAST(:ids AS uuid[])))
            ORDER BY d.uploaded_at, p.document_id, p.page_no
            """
        ),
        {"c": case_id, "ids": document_ids},
    )
    return [dict(r) for r in rows.mappings()]


async def stored_page_numbers(session: AsyncSession, document_id: UUID) -> set[int]:
    rows = await session.execute(
        text("SELECT DISTINCT page_no FROM public.extracted_pages WHERE document_id = :d"), {"d": document_id}
    )
    return {r[0] for r in rows.all()}


async def record_page_done(session: AsyncSession, document_id: UUID, pages_done: int,
                           failed_pages: list[int], page_seconds: float | None = None) -> None:
    """Progress and lease renewal, written in the same transaction as the page itself.

    page_seconds feeds a moving average (weight 0.8 on history) that the API turns into an ETA.
    """
    await session.execute(
        text("UPDATE public.documents SET pages_done = :n, failed_pages = :f, processing_heartbeat_at = now(), "
             "page_seconds = CASE WHEN CAST(:s AS real) IS NULL THEN page_seconds "
             "WHEN page_seconds IS NULL THEN CAST(:s AS real) "
             "ELSE 0.8 * page_seconds + 0.2 * CAST(:s AS real) END WHERE id = :id"),
        {"n": pages_done, "f": failed_pages, "id": document_id, "s": page_seconds},
    )


async def case_usage(session: AsyncSession, case_id: UUID, exclude_id: UUID | None = None) -> tuple[int, int]:
    """(documents, pages) the case already holds; deleted and rejected documents do not count.

    A pending upload counts as one document and one page until it is finalized.
    """
    row = (await session.execute(
        text("SELECT count(*), coalesce(sum(coalesce(pages_total, page_count, 1)), 0) FROM public.documents "
             "WHERE case_id = :c AND processing_status NOT IN ('deleted','rejected') "
             "AND (CAST(:x AS uuid) IS NULL OR id <> CAST(:x AS uuid))"),
        {"c": case_id, "x": exclude_id})).one()
    return int(row[0]), int(row[1])


async def lock_case_uploads(session: AsyncSession, case_id: UUID) -> None:
    """Serialises uploads to one case until the transaction ends (limits are checked under this lock)."""
    await session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(CAST(:c AS text), 0))"),
                          {"c": str(case_id)})


async def queue_for_retry(session: AsyncSession, document_id: UUID, failed_pages: list[int]) -> None:
    """Back to the queue with the given pages forgotten, so the worker reads only those again."""
    await session.execute(
        text("UPDATE public.documents SET processing_status = 'queued', processing_error = NULL, "
             "failed_pages = :f, processing_heartbeat_at = NULL WHERE id = :id"),
        {"f": failed_pages, "id": document_id},
    )


async def claim_next_document(session: AsyncSession, lease_seconds: int) -> dict | None:
    row = (await session.execute(
        text("SELECT id, case_id, uploaded_by FROM app.claim_next_document(make_interval(secs => :s))"),
        {"s": lease_seconds},
    )).mappings().first()
    return dict(row) if row else None


async def claim_next_extraction(session: AsyncSession, lease_seconds: int) -> dict | None:
    row = (await session.execute(
        text("SELECT id, case_id, requested_by FROM app.claim_next_extraction(make_interval(secs => :s))"),
        {"s": lease_seconds},
    )).mappings().first()
    return dict(row) if row else None


async def page_stats(session: AsyncSession, document_id: UUID) -> dict:
    row = (await session.execute(
        text(
            """
            SELECT count(*) AS pages,
                   count(*) FILTER (WHERE quality_flag <> 'ok') AS needs_review,
                   count(*) FILTER (WHERE source_method = 'ocr') AS ocr_pages,
                   count(*) FILTER (WHERE ocr_engine = 'not_configured') AS ocr_unavailable,
                   array_agg(DISTINCT language) FILTER (WHERE language <> 'unknown') AS languages
            FROM public.extracted_pages WHERE document_id = :d AND is_current
            """
        ),
        {"d": document_id},
    )).mappings().one()
    languages = set(row["languages"] or [])
    language = "unknown" if not languages else (next(iter(languages)) if len(languages) == 1 else "mixed")
    return {**dict(row), "language": language}
