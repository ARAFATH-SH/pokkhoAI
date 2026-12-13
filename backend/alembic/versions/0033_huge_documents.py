"""Huge documents: ETA speed, paused-on-quota extractions, per-case text size, storage stats.

documents.page_seconds: moving average of seconds per page, written with every page, so the API can
  show an ETA from the measured speed of this very document.
fact_extractions: status 'paused_quota' (the AI limit was reached; the job waits until resume_at and
  the worker resumes it by itself), pages_done (progress in pages), resume_at. The one-active index
  covers 'paused_quota' so a paused document cannot be extracted a second time.
app.claim_next_extraction also takes paused jobs whose resume_at has passed.
app.storage_stats(): SECURITY DEFINER, refuses anyone who is not an admin user; returns database size
  and the text size per case for the admin storage endpoint.

Revision ID: 0033_huge_documents
Revises: 0032_large_documents
"""

from alembic import op

revision = "0033_huge_documents"
down_revision = "0032_large_documents"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("SET ROLE app_owner")
    op.execute("ALTER TABLE public.documents ADD COLUMN IF NOT EXISTS page_seconds real")
    op.execute("GRANT UPDATE (page_seconds) ON public.documents TO app_user")

    op.execute("ALTER TABLE public.fact_extractions DROP CONSTRAINT IF EXISTS fact_extractions_status_check")
    op.execute(
        "ALTER TABLE public.fact_extractions ADD CONSTRAINT fact_extractions_status_check "
        "CHECK (status IN ('running','paused_quota','succeeded','partial','failed','superseded'))"
    )
    op.execute(
        """
        ALTER TABLE public.fact_extractions
          ADD COLUMN IF NOT EXISTS pages_done int NOT NULL DEFAULT 0 CHECK (pages_done >= 0),
          ADD COLUMN IF NOT EXISTS resume_at timestamptz
        """
    )
    op.execute("GRANT UPDATE (pages_done, resume_at) ON public.fact_extractions TO app_user")
    op.execute("DROP INDEX IF EXISTS public.ux_fact_extractions_active_case")
    op.execute(
        "CREATE UNIQUE INDEX ux_fact_extractions_active_case "
        "ON public.fact_extractions (case_id, document_id, content_hash) "
        "WHERE status IN ('running','paused_quota','succeeded','partial')"
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION app.claim_next_extraction(p_lease interval)
        RETURNS TABLE (id uuid, case_id uuid, requested_by uuid)
        LANGUAGE plpgsql SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
          v_id uuid;
        BEGIN
          SELECT e.id INTO v_id FROM public.fact_extractions e
          WHERE (e.status = 'running' AND (e.heartbeat_at IS NULL OR e.heartbeat_at < now() - p_lease))
             OR (e.status = 'paused_quota' AND (e.resume_at IS NULL OR e.resume_at <= now()))
          ORDER BY e.created_at, e.id
          LIMIT 1 FOR UPDATE SKIP LOCKED;
          IF v_id IS NULL THEN
            RETURN;
          END IF;
          UPDATE public.fact_extractions SET status = 'running', resume_at = NULL, heartbeat_at = now()
          WHERE public.fact_extractions.id = v_id;
          RETURN QUERY SELECT e.id, e.case_id, e.requested_by FROM public.fact_extractions e WHERE e.id = v_id;
        END
        $$
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION app.storage_stats()
        RETURNS TABLE (case_id uuid, text_bytes bigint, pages bigint, documents bigint, database_bytes bigint)
        LANGUAGE plpgsql STABLE SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        BEGIN
          IF NOT EXISTS (SELECT 1 FROM public.users u WHERE u.id = app.current_user_id() AND u.role = 'admin') THEN
            RAISE EXCEPTION 'admin only' USING ERRCODE = '42501';
          END IF;
          RETURN QUERY
            SELECT c.id,
                   coalesce(sum(octet_length(p.text)), 0)::bigint,
                   count(p.id)::bigint,
                   (SELECT count(*) FROM public.documents d
                     WHERE d.case_id = c.id AND d.processing_status <> 'deleted')::bigint,
                   pg_database_size(current_database())
            FROM public.cases c
            LEFT JOIN public.extracted_pages p ON p.case_id = c.id
            GROUP BY c.id;
        END
        $$
        """
    )
    op.execute("REVOKE ALL ON FUNCTION app.storage_stats() FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION app.storage_stats() TO app_user")
    op.execute("RESET ROLE")


def downgrade() -> None:
    op.execute("SET ROLE app_owner")
    op.execute("DROP FUNCTION IF EXISTS app.storage_stats()")
    op.execute("DROP INDEX IF EXISTS public.ux_fact_extractions_active_case")
    op.execute(
        "CREATE UNIQUE INDEX ux_fact_extractions_active_case "
        "ON public.fact_extractions (case_id, document_id, content_hash) "
        "WHERE status IN ('running','succeeded','partial')"
    )
    op.execute("UPDATE public.fact_extractions SET status = 'failed' WHERE status = 'paused_quota'")
    op.execute("ALTER TABLE public.fact_extractions DROP CONSTRAINT IF EXISTS fact_extractions_status_check")
    op.execute(
        "ALTER TABLE public.fact_extractions ADD CONSTRAINT fact_extractions_status_check "
        "CHECK (status IN ('running','succeeded','partial','failed','superseded'))"
    )
    op.execute("ALTER TABLE public.fact_extractions DROP COLUMN IF EXISTS resume_at, "
               "DROP COLUMN IF EXISTS pages_done")
    op.execute("ALTER TABLE public.documents DROP COLUMN IF EXISTS page_seconds")
    op.execute("RESET ROLE")
