"""SQL for ai_runs, case_facts, and case_fact_sources (app_user, RLS)."""

import json
from collections import defaultdict
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

FACT_FIELDS = """
    f.id, f.lineage_id, f.version, f.supersedes_id, f.is_current, f.category, f.statement,
    f.attributes, f.statement_type, f.origin, f.fact_status, f.source_check, f.review_status,
    f.review_note, f.reviewed_by, f.reviewed_at, f.extraction_run_id, f.created_by, f.created_at,
    (f.is_current AND f.review_status <> 'lawyer_rejected'
     AND (f.statement_type = 'lawyer_entered' OR f.review_status = 'lawyer_reviewed')) AS usable_in_analysis,
    EXISTS (SELECT 1 FROM public.case_fact_sources ds JOIN public.documents dd ON dd.id = ds.document_id
            WHERE ds.fact_id = f.id AND dd.deleted_at IS NOT NULL) AS source_document_deleted,
    (f.review_status = 'draft' AND EXISTS (
       SELECT 1 FROM public.fact_extractions fe
       WHERE fe.run_id = f.extraction_run_id AND fe.status IN ('cancelling','cancelled'))) AS from_cancelled_extraction
"""


async def create_run(session: AsyncSession, values: dict[str, Any]) -> UUID:
    return await session.scalar(
        text(
            """
            INSERT INTO public.ai_runs
              (case_id, organization_id, requested_by, run_type, agent, provider, model, prompt_version,
               input_hash, settings, status, started_at)
            VALUES
              (:case_id, :organization_id, :requested_by, 'fact_extraction', 'fact_extractor', :provider,
               :model, :prompt_version, :input_hash, CAST(:settings AS jsonb), 'running', now())
            RETURNING id
            """
        ),
        {**values, "settings": json.dumps(values["settings"])},
    )


async def finish_run(session: AsyncSession, run_id: UUID, status: str, attempts: int, error: str | None) -> None:
    await session.execute(
        text(
            "UPDATE public.ai_runs SET status = :s, attempts = :a, error = :e, finished_at = now() "
            "WHERE id = :id"
        ),
        {"s": status, "a": attempts, "e": error, "id": run_id},
    )


async def get_run_attempts(session: AsyncSession, run_id: UUID) -> int:
    return await session.scalar(text("SELECT attempts FROM public.ai_runs WHERE id = :id"), {"id": run_id})


async def finish_run_status(session: AsyncSession, run_id: UUID, status: str, error: str | None) -> None:
    await session.execute(
        text("UPDATE public.ai_runs SET status = :s, error = :e, finished_at = now() WHERE id = :id"),
        {"s": status, "e": error, "id": run_id},
    )


async def insert_fact(session: AsyncSession, values: dict[str, Any]) -> UUID:
    return await session.scalar(
        text(
            """
            INSERT INTO public.case_facts
              (case_id, organization_id, lineage_id, version, supersedes_id, is_current, category, statement,
               attributes, statement_type, fact_status, origin, source_check, extraction_run_id, created_by,
               normalized_hash)
            VALUES
              (:case_id, :organization_id, :lineage_id, :version, :supersedes_id, true, :category, :statement,
               CAST(:attributes AS jsonb), :statement_type, :fact_status, :origin, :source_check,
               :extraction_run_id, :created_by, :normalized_hash)
            RETURNING id
            """
        ),
        {"normalized_hash": None, **values,
         "attributes": json.dumps(values["attributes"], ensure_ascii=False)},
    )


async def insert_source(session: AsyncSession, values: dict[str, Any]) -> None:
    await session.execute(
        text(
            """
            INSERT INTO public.case_fact_sources
              (fact_id, case_id, organization_id, source_kind, document_id, page_id, page_no, quote, quote_check,
               quote_start, quote_end, quote_match)
            VALUES
              (:fact_id, :case_id, :organization_id, :source_kind, :document_id, :page_id, :page_no, :quote,
               :quote_check, :quote_start, :quote_end, :quote_match)
            """
        ),
        values,
    )


async def retire_fact(session: AsyncSession, fact_id: UUID) -> bool:
    result = await session.execute(
        text("UPDATE public.case_facts SET is_current = false WHERE id = :id AND is_current"), {"id": fact_id}
    )
    return result.rowcount == 1


async def review_fact(session: AsyncSession, fact_id: UUID, status: str, reviewer: UUID, note: str | None) -> bool:
    result = await session.execute(
        text(
            """
            UPDATE public.case_facts
            SET review_status = :s, reviewed_by = :r, reviewed_at = now(), review_note = :n
            WHERE id = :id AND is_current AND review_status = 'draft'
            """
        ),
        {"s": status, "r": reviewer, "n": note, "id": fact_id},
    )
    return result.rowcount == 1


async def _with_sources(session: AsyncSession, rows: list[dict]) -> list[dict]:
    if not rows:
        return []
    sources = await session.execute(
        text(
            """
            SELECT id, fact_id, source_kind, document_id, page_id, page_no, quote, quote_check,
                   quote_start, quote_end, quote_match
            FROM public.case_fact_sources WHERE fact_id = ANY(CAST(:ids AS uuid[])) ORDER BY created_at, id
            """
        ),
        {"ids": [r["id"] for r in rows]},
    )
    by_fact: dict[UUID, list[dict]] = defaultdict(list)
    for source in sources.mappings():
        by_fact[source["fact_id"]].append(dict(source))
    return [{**r, "sources": by_fact[r["id"]]} for r in rows]


async def get_fact(session: AsyncSession, case_id: UUID, fact_id: UUID) -> dict | None:
    row = (
        await session.execute(
            text(f"SELECT {FACT_FIELDS} FROM public.case_facts f WHERE f.id = :id AND f.case_id = :c"),
            {"id": fact_id, "c": case_id},
        )
    ).mappings().first()
    return (await _with_sources(session, [dict(row)]))[0] if row else None


async def list_facts(
    session: AsyncSession, case_id: UUID, review_status: str | None, statement_type: str | None,
    include_rejected: bool,
) -> list[dict]:
    rows = await session.execute(
        text(
            f"""
            SELECT {FACT_FIELDS} FROM public.case_facts f
            WHERE f.case_id = :c AND f.is_current
              AND (CAST(:rs AS text) IS NULL OR f.review_status = :rs)
              AND (CAST(:st AS text) IS NULL OR f.statement_type = :st)
              AND (:inc OR f.review_status <> 'lawyer_rejected')
            ORDER BY f.created_at, f.id
            """
        ),
        {"c": case_id, "rs": review_status, "st": statement_type, "inc": include_rejected},
    )
    return await _with_sources(session, [dict(r) for r in rows.mappings()])


async def facts_for_runs(session: AsyncSession, run_ids: list[UUID]) -> list[dict]:
    rows = await session.execute(
        text(f"SELECT {FACT_FIELDS} FROM public.case_facts f "
             "WHERE f.extraction_run_id = ANY(CAST(:r AS uuid[])) ORDER BY f.created_at, f.id"),
        {"r": run_ids},
    )
    return await _with_sources(session, [dict(r) for r in rows.mappings()])


async def lineage_history(session: AsyncSession, case_id: UUID, fact_id: UUID) -> list[dict]:
    rows = await session.execute(
        text(
            f"""
            SELECT {FACT_FIELDS} FROM public.case_facts f
            WHERE f.case_id = :c
              AND f.lineage_id = (SELECT lineage_id FROM public.case_facts WHERE id = :id AND case_id = :c)
            ORDER BY f.version DESC
            """
        ),
        {"c": case_id, "id": fact_id},
    )
    return await _with_sources(session, [dict(r) for r in rows.mappings()])


async def facts_for_analysis(session: AsyncSession, case_id: UUID) -> list[dict]:
    rows = await session.execute(
        text(
            f"SELECT {FACT_FIELDS} FROM public.case_facts_for_analysis f WHERE f.case_id = :c "
            "ORDER BY f.created_at, f.id"
        ),
        {"c": case_id},
    )
    return await _with_sources(session, [dict(r) for r in rows.mappings()])


# ------------------------------------------------------------- per-document extractions
STALE_RUNNING_MINUTES = 30


async def expire_stale_extractions(session: AsyncSession, case_id: UUID) -> None:
    """A crashed worker must not lock a document forever."""
    await session.execute(
        text(
            "UPDATE public.fact_extractions SET status = 'failed', finished_at = now() "
            "WHERE case_id = :c AND status = 'running' "
            "AND created_at < now() - make_interval(mins => :m)"
        ),
        {"c": case_id, "m": STALE_RUNNING_MINUTES},
    )


async def active_extractions(session: AsyncSession, case_id: UUID, document_ids: list[UUID]) -> list[dict]:
    """Running or succeeded extractions for these documents (any content hash)."""
    rows = await session.execute(
        text(
            """
            SELECT id, document_id, content_hash, status, created_at, finished_at, provider, model,
                   facts_created, facts_skipped, chunks_done, chunks_total, failed_chunks, pages_done, pages_read,
                   resume_at
            FROM public.fact_extractions
            WHERE case_id = :c AND document_id = ANY(CAST(:ids AS uuid[])) AND status IN ('running','paused_quota','cancelling','succeeded','partial')
            ORDER BY created_at DESC
            """
        ),
        {"c": case_id, "ids": document_ids},
    )
    return [dict(r) for r in rows.mappings()]


async def supersede_extractions(session: AsyncSession, case_id: UUID, document_id: UUID) -> None:
    await session.execute(
        text("UPDATE public.fact_extractions SET status = 'superseded' "
             "WHERE case_id = :c AND document_id = :d AND status IN ('succeeded','partial','cancelled')"),
        {"c": case_id, "d": document_id},
    )


async def claim_extraction(session: AsyncSession, values: dict[str, Any]) -> UUID | None:
    """Insert the running row; None when another request holds (or finished) this document version.

    `inline` stamps the heartbeat so the worker leaves it to the request that created it.
    """
    return await session.scalar(
        text(
            """
            INSERT INTO public.fact_extractions
              (case_id, organization_id, document_id, content_hash, run_id, status, pages_read, chunks_total,
               replace_drafts, heartbeat_at, requested_by, provider, model)
            VALUES (:case_id, :organization_id, :document_id, :content_hash, :run_id, 'running', :pages_read,
                    :chunks_total, :replace_drafts, CASE WHEN :inline THEN now() END, :requested_by,
                    :provider, :model)
            ON CONFLICT (case_id, document_id, content_hash) WHERE status IN ('running','paused_quota','cancelling','succeeded','partial')
            DO NOTHING
            RETURNING id
            """
        ),
        values,
    )


async def finish_extraction(session: AsyncSession, extraction_id: UUID, *, status: str) -> None:
    await session.execute(
        text("UPDATE public.fact_extractions SET status = :s, finished_at = now(), heartbeat_at = now() "
             "WHERE id = :id"),
        {"s": status, "id": extraction_id},
    )


async def pause_extraction(session: AsyncSession, extraction_id: UUID, minutes: int) -> None:
    """The AI limit was reached: wait, keep the progress, let the worker resume it later."""
    await session.execute(
        text("UPDATE public.fact_extractions SET status = 'paused_quota', heartbeat_at = now(), "
             "resume_at = now() + make_interval(mins => :m) WHERE id = :id"),
        {"m": minutes, "id": extraction_id},
    )


async def record_chunk(session: AsyncSession, extraction_id: UUID, *, chunks_done: int, chunks_total: int,
                       failed_chunks: list[int], created: int, skipped: int, pages_done: int = 0) -> None:
    """Chunk progress and lease renewal, in the same transaction as the chunk's facts."""
    await session.execute(
        text(
            "UPDATE public.fact_extractions SET chunks_done = :d, chunks_total = :t, failed_chunks = :f, "
            "facts_created = facts_created + :n, facts_skipped = facts_skipped + :k, pages_done = :p, "
            "heartbeat_at = now() "
            "WHERE id = :id"
        ),
        {"d": chunks_done, "t": chunks_total, "f": failed_chunks, "n": created, "k": skipped, "p": pages_done, "id": extraction_id},
    )


async def add_run_attempts(session: AsyncSession, run_id: UUID, attempts: int) -> None:
    await session.execute(text("UPDATE public.ai_runs SET attempts = attempts + :a WHERE id = :id"),
                          {"a": attempts, "id": run_id})


async def newest_extraction(session: AsyncSession, case_id: UUID, document_id: UUID,
                             lock: bool = False) -> dict | None:
    """The newest extraction row of a document (superseded ones are history and ignored)."""
    row = (await session.execute(
        text("SELECT id, case_id, document_id, run_id, status, content_hash, chunks_done, chunks_total, "
             "facts_created, requested_by FROM public.fact_extractions "
             "WHERE case_id = :c AND document_id = :d AND status <> 'superseded' "
             "ORDER BY created_at DESC, id DESC LIMIT 1" + (" FOR UPDATE" if lock else "")),
        {"c": case_id, "d": document_id},
    )).mappings().first()
    return dict(row) if row else None


async def request_cancel(session: AsyncSession, extraction_id: UUID, user_id: UUID) -> None:
    await session.execute(
        text("UPDATE public.fact_extractions SET status = 'cancelling', cancel_requested_at = now(), "
             "cancel_requested_by = :u WHERE id = :id AND status = 'running'"),
        {"u": user_id, "id": extraction_id})


async def cancel_paused(session: AsyncSession, extraction_id: UUID, user_id: UUID, run_id: UUID | None) -> None:
    """A paused job has no worker holding it: it is cancelled at once, so it will not auto-resume."""
    await session.execute(
        text("UPDATE public.fact_extractions SET status = 'cancelled', resume_at = NULL, finished_at = now(), "
             "cancel_requested_at = now(), cancel_requested_by = :u WHERE id = :id AND status = 'paused_quota'"),
        {"u": user_id, "id": extraction_id})
    if run_id is not None:
        await session.execute(text("UPDATE public.ai_runs SET status = 'cancelled', finished_at = now() "
                                   "WHERE id = :r AND status = 'running'"), {"r": run_id})


async def is_cancelling(session: AsyncSession, extraction_id: UUID) -> bool:
    return await session.scalar(
        text("SELECT status = 'cancelling' FROM public.fact_extractions WHERE id = :id"), {"id": extraction_id}) is True


async def reopen_cancelled(session: AsyncSession, extraction_id: UUID, run_id: UUID | None) -> None:
    """Resume: the same row continues from chunks_done. heartbeat NULL lets the worker claim it at once."""
    await session.execute(
        text("UPDATE public.fact_extractions SET status = 'running', finished_at = NULL, heartbeat_at = NULL, "
             "resume_at = NULL, cancel_requested_at = NULL, cancel_requested_by = NULL "
             "WHERE id = :id AND status = 'cancelled'"), {"id": extraction_id})
    if run_id is not None:
        await session.execute(text("UPDATE public.ai_runs SET status = 'running', finished_at = NULL WHERE id = :r"),
                              {"r": run_id})


async def get_extraction(session: AsyncSession, extraction_id: UUID) -> dict | None:
    row = (await session.execute(
        text(
            "SELECT id, case_id, document_id, run_id, status, chunks_done, chunks_total, failed_chunks, "
            "replace_drafts, facts_created, facts_skipped, requested_by, provider, model "
            "FROM public.fact_extractions WHERE id = :id"
        ),
        {"id": extraction_id},
    )).mappings().first()
    return dict(row) if row else None


async def latest_extractions(session: AsyncSession, case_id: UUID) -> dict[UUID, dict]:
    """The newest running/succeeded extraction per document, for the grouped view."""
    rows = await session.execute(
        text(
            """
            SELECT DISTINCT ON (document_id) document_id, content_hash, status, provider, model, pages_read,
                   facts_created, facts_skipped, chunks_done, chunks_total, failed_chunks, pages_done, resume_at, created_at,
                   finished_at
            FROM public.fact_extractions
            WHERE case_id = :c AND status IN ('running','paused_quota','cancelling','cancelled','succeeded','partial')
            ORDER BY document_id, created_at DESC
            """
        ),
        {"c": case_id},
    )
    return {r["document_id"]: dict(r) for r in rows.mappings()}


async def case_documents(session: AsyncSession, case_id: UUID) -> list[dict]:
    rows = await session.execute(
        text(
            """
            SELECT id, title, original_filename, uploaded_at, page_count, processing_status, processed_at,
                   (deleted_at IS NOT NULL OR processing_status = 'deleted') AS deleted
            FROM public.documents
            WHERE case_id = :c
              AND (processing_status <> 'deleted' OR EXISTS (
                     -- a deleted document stays visible only while its (confirmed) facts do
                     SELECT 1 FROM public.case_fact_sources s JOIN public.case_facts f ON f.id = s.fact_id
                     WHERE s.document_id = documents.id AND f.is_current AND f.review_status <> 'lawyer_rejected'))
            ORDER BY uploaded_at, id
            """
        ),
        {"c": case_id},
    )
    return [dict(r) for r in rows.mappings()]


async def reject_document_drafts(session: AsyncSession, case_id: UUID, document_id: UUID, reviewer: UUID,
                                 note: str, except_run_id: UUID | None = None) -> list[UUID]:
    """Reject the AI drafts that cite only this document. Confirmed, edited and lawyer facts stay."""
    rows = await session.execute(
        text(
            """
            UPDATE public.case_facts AS f
            SET review_status = 'lawyer_rejected', reviewed_by = :r, reviewed_at = now(), review_note = :n
            WHERE f.case_id = :c AND f.is_current AND f.review_status = 'draft' AND f.origin IN ('ai','ai_mock')
              AND f.extraction_run_id IS DISTINCT FROM CAST(:keep AS uuid)
              AND EXISTS (SELECT 1 FROM public.case_fact_sources s
                          WHERE s.fact_id = f.id AND s.document_id = :d)
              AND NOT EXISTS (SELECT 1 FROM public.case_fact_sources s
                              WHERE s.fact_id = f.id AND s.document_id IS DISTINCT FROM :d)
            RETURNING f.id
            """
        ),
        {"c": case_id, "d": document_id, "r": reviewer, "n": note, "keep": except_run_id},
    )
    return [r[0] for r in rows.all()]


async def draft_ids_for_document(session: AsyncSession, case_id: UUID, document_id: UUID,
                                 except_run_id: UUID | None = None) -> list[UUID]:
    rows = await session.execute(
        text(
            """
            SELECT f.id FROM public.case_facts f
            WHERE f.case_id = :c AND f.is_current AND f.review_status = 'draft' AND f.origin IN ('ai','ai_mock')
              AND f.extraction_run_id IS DISTINCT FROM CAST(:keep AS uuid)
              AND EXISTS (SELECT 1 FROM public.case_fact_sources s WHERE s.fact_id = f.id AND s.document_id = :d)
              AND NOT EXISTS (SELECT 1 FROM public.case_fact_sources s
                              WHERE s.fact_id = f.id AND s.document_id IS DISTINCT FROM :d)
            """
        ),
        {"c": case_id, "d": document_id, "keep": except_run_id},
    )
    return [r[0] for r in rows.all()]


async def confirm_verified_for_document(session: AsyncSession, case_id: UUID, document_id: UUID,
                                        reviewer: UUID) -> list[UUID]:
    """Confirm current drafts of this document whose quotes were all verified in code."""
    rows = await session.execute(
        text(
            """
            UPDATE public.case_facts AS f
            SET review_status = 'lawyer_reviewed', reviewed_by = :r, reviewed_at = now()
            WHERE f.case_id = :c AND f.is_current AND f.review_status = 'draft'
              AND f.statement_type = 'document_says' AND f.source_check = 'passed'
              AND EXISTS (SELECT 1 FROM public.case_fact_sources s
                          WHERE s.fact_id = f.id AND s.document_id = :d)
              AND NOT EXISTS (SELECT 1 FROM public.case_fact_sources s
                              WHERE s.fact_id = f.id AND s.document_id IS NOT NULL
                                AND s.document_id <> :d)
              AND NOT EXISTS (SELECT 1 FROM public.case_fact_sources s
                              WHERE s.fact_id = f.id AND s.source_kind = 'document_page'
                                AND s.quote_check <> 'passed')
            RETURNING f.id
            """
        ),
        {"c": case_id, "d": document_id, "r": reviewer},
    )
    return [r[0] for r in rows.all()]
