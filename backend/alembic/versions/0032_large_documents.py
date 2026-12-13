"""Large documents: persisted job state for OCR and fact extraction.

documents: pages_total, pages_done, failed_pages (page numbers that could not be read; retryable),
  processing_heartbeat_at (the lease a worker renews after each page). The 20 MB size check
  becomes 100 MB (the application limit is Settings.max_upload_mb, default 50).
fact_extractions: status 'partial' (some chunks failed), chunks_total / chunks_done / failed_chunks,
  heartbeat_at, replace_drafts. The one-active-extraction index now also covers 'partial'.
app.claim_next_document / app.claim_next_extraction: SECURITY DEFINER queue pops for the single
  in-process worker (FOR UPDATE SKIP LOCKED). A job whose heartbeat is older than the lease is
  taken over, which is how a restart resumes at the last finished page or chunk.
app.fail_stuck_documents now measures from the heartbeat, so a long document that keeps
  making progress is never swept.

Revision ID: 0032_large_documents
Revises: 0031_fact_extr_case_scope
"""

from alembic import op

revision = "0032_large_documents"
down_revision = "0031_fact_extr_case_scope"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("SET ROLE app_owner")
    op.execute(
        """
        ALTER TABLE public.documents
          ADD COLUMN IF NOT EXISTS pages_total int CHECK (pages_total IS NULL OR pages_total >= 0),
          ADD COLUMN IF NOT EXISTS pages_done int NOT NULL DEFAULT 0 CHECK (pages_done >= 0),
          ADD COLUMN IF NOT EXISTS failed_pages int[] NOT NULL DEFAULT '{}',
          ADD COLUMN IF NOT EXISTS processing_heartbeat_at timestamptz
        """
    )
    op.execute("ALTER TABLE public.documents DROP CONSTRAINT IF EXISTS documents_size_bytes_check")
    op.execute(
        "ALTER TABLE public.documents ADD CONSTRAINT documents_size_bytes_check "
        "CHECK (size_bytes > 0 AND size_bytes <= 104857600)"
    )
    op.execute(
        "GRANT UPDATE (pages_total, pages_done, failed_pages, processing_heartbeat_at, processing_status, "
        "processing_error) ON public.documents TO app_user"
    )

    op.execute("ALTER TABLE public.fact_extractions DROP CONSTRAINT IF EXISTS fact_extractions_status_check")
    op.execute(
        "ALTER TABLE public.fact_extractions ADD CONSTRAINT fact_extractions_status_check "
        "CHECK (status IN ('running','succeeded','partial','failed','superseded'))"
    )
    op.execute(
        """
        ALTER TABLE public.fact_extractions
          ADD COLUMN IF NOT EXISTS chunks_total int NOT NULL DEFAULT 0,
          ADD COLUMN IF NOT EXISTS chunks_done int NOT NULL DEFAULT 0,
          ADD COLUMN IF NOT EXISTS failed_chunks int[] NOT NULL DEFAULT '{}',
          ADD COLUMN IF NOT EXISTS replace_drafts boolean NOT NULL DEFAULT false,
          ADD COLUMN IF NOT EXISTS heartbeat_at timestamptz
        """
    )
    op.execute("DROP INDEX IF EXISTS public.ux_fact_extractions_active_case")
    op.execute(
        "CREATE UNIQUE INDEX ux_fact_extractions_active_case "
        "ON public.fact_extractions (case_id, document_id, content_hash) "
        "WHERE status IN ('running','succeeded','partial')"
    )
    op.execute(
        "GRANT UPDATE (chunks_total, chunks_done, failed_chunks, heartbeat_at) "
        "ON public.fact_extractions TO app_user"
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION app.claim_next_document(p_lease interval)
        RETURNS TABLE (id uuid, case_id uuid, uploaded_by uuid)
        LANGUAGE plpgsql SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
          v_id uuid;
        BEGIN
          SELECT d.id INTO v_id FROM public.documents d
          WHERE d.processing_status = 'queued'
             OR (d.processing_status = 'processing'
                 AND coalesce(d.processing_heartbeat_at, d.processing_started_at, d.uploaded_at)
                     < now() - p_lease)
          ORDER BY d.uploaded_at, d.id
          LIMIT 1 FOR UPDATE SKIP LOCKED;
          IF v_id IS NULL THEN
            RETURN;
          END IF;
          UPDATE public.documents SET processing_status = 'processing', processing_error = NULL,
                 processing_started_at = coalesce(processing_started_at, now()),
                 processing_heartbeat_at = now()
          WHERE public.documents.id = v_id;
          RETURN QUERY SELECT d.id, d.case_id, d.uploaded_by FROM public.documents d WHERE d.id = v_id;
        END
        $$
        """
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
          WHERE e.status = 'running' AND (e.heartbeat_at IS NULL OR e.heartbeat_at < now() - p_lease)
          ORDER BY e.created_at, e.id
          LIMIT 1 FOR UPDATE SKIP LOCKED;
          IF v_id IS NULL THEN
            RETURN;
          END IF;
          UPDATE public.fact_extractions SET heartbeat_at = now() WHERE public.fact_extractions.id = v_id;
          RETURN QUERY SELECT e.id, e.case_id, e.requested_by FROM public.fact_extractions e WHERE e.id = v_id;
        END
        $$
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION app.fail_stuck_documents(p_older_than interval) RETURNS integer
        LANGUAGE plpgsql SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
          v_id uuid;
          v_case uuid;
          v_count integer := 0;
        BEGIN
          IF p_older_than IS NULL OR p_older_than < interval '5 minutes' THEN
            RAISE EXCEPTION 'older_than must be at least 5 minutes';
          END IF;
          FOR v_id, v_case IN
            UPDATE public.documents
            SET processing_status = 'failed', processing_error = 'processing_timeout'
            WHERE processing_status = 'processing'
              AND coalesce(processing_heartbeat_at, processing_started_at, uploaded_at) < now() - p_older_than
            RETURNING id, case_id
          LOOP
            v_count := v_count + 1;
            PERFORM app.write_audit_event(
              NULL, NULL, NULL, 'system', 'document.processing_timed_out', 'document', v_id,
              NULL, NULL, NULL,
              jsonb_build_object('case_id', v_case, 'older_than', p_older_than::text)
            );
          END LOOP;
          RETURN v_count;
        END
        $$
        """
    )
    for function in ("app.claim_next_document(interval)", "app.claim_next_extraction(interval)"):
        op.execute(f"REVOKE ALL ON FUNCTION {function} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {function} TO app_user")
    op.execute("RESET ROLE")


def downgrade() -> None:
    op.execute("SET ROLE app_owner")
    op.execute("DROP FUNCTION IF EXISTS app.claim_next_extraction(interval)")
    op.execute("DROP FUNCTION IF EXISTS app.claim_next_document(interval)")
    op.execute("DROP INDEX IF EXISTS public.ux_fact_extractions_active_case")
    op.execute(
        "CREATE UNIQUE INDEX ux_fact_extractions_active_case "
        "ON public.fact_extractions (case_id, document_id, content_hash) WHERE status IN ('running','succeeded')"
    )
    op.execute("RESET ROLE")
