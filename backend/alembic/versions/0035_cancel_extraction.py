"""Cancel running fact extractions and document processing.

fact_extractions.status gains 'cancelling' (asked to stop; the worker stops between chunks and keeps
  the lock until then) and 'cancelled' (stopped; lock released). The one-active index covers
  'cancelling' but not 'cancelled', so a cancelled document can be resumed or restarted.
documents.processing_status gains 'cancelling' and 'cancelled' (OCR stops after the current page).
cancel_requested_at / cancel_requested_by record who asked and when (the audit log has the same).
app.settle_cancelling(lease): a cancel that no live worker is finishing (restart, crash) is settled to
  'cancelled' once its heartbeat is older than the lease. SECURITY DEFINER, same pattern as the job queue.

Revision ID: 0035_cancel_extraction
Revises: 0034_processing_error_detail
"""

from alembic import op

revision = "0035_cancel_extraction"
down_revision = "0034_processing_error_detail"
branch_labels = None
depends_on = None

EXTRACTION_STATUSES = "'running','paused_quota','cancelling','cancelled','succeeded','partial','failed','superseded'"
OLD_EXTRACTION_STATUSES = "'running','paused_quota','succeeded','partial','failed','superseded'"
DOCUMENT_STATUSES = "'pending_upload','queued','processing','cancelling','cancelled','ready','needs_review','failed','deleted','rejected'"
OLD_DOCUMENT_STATUSES = "'pending_upload','queued','processing','ready','needs_review','failed','deleted','rejected'"


def upgrade() -> None:
    op.execute("SET ROLE app_owner")
    op.execute("ALTER TABLE public.fact_extractions DROP CONSTRAINT IF EXISTS fact_extractions_status_check")
    op.execute(f"ALTER TABLE public.fact_extractions ADD CONSTRAINT fact_extractions_status_check "
               f"CHECK (status IN ({EXTRACTION_STATUSES}))")
    op.execute(
        "ALTER TABLE public.fact_extractions ADD COLUMN IF NOT EXISTS cancel_requested_at timestamptz, "
        "ADD COLUMN IF NOT EXISTS cancel_requested_by uuid REFERENCES public.users(id)")
    op.execute("GRANT UPDATE (cancel_requested_at, cancel_requested_by) "
               "ON public.fact_extractions TO app_user")
    op.execute("DROP INDEX IF EXISTS public.ux_fact_extractions_active_case")
    op.execute(
        "CREATE UNIQUE INDEX ux_fact_extractions_active_case "
        "ON public.fact_extractions (case_id, document_id, content_hash) "
        "WHERE status IN ('running','paused_quota','cancelling','succeeded','partial')")

    op.execute("ALTER TABLE public.documents DROP CONSTRAINT IF EXISTS documents_processing_status_check")
    op.execute(f"ALTER TABLE public.documents ADD CONSTRAINT documents_processing_status_check "
               f"CHECK (processing_status IN ({DOCUMENT_STATUSES}))")
    op.execute(
        "ALTER TABLE public.documents ADD COLUMN IF NOT EXISTS cancel_requested_at timestamptz, "
        "ADD COLUMN IF NOT EXISTS cancel_requested_by uuid REFERENCES public.users(id)")
    op.execute("GRANT UPDATE (cancel_requested_at, cancel_requested_by) ON public.documents TO app_user")

    op.execute(
        """
        CREATE OR REPLACE FUNCTION app.settle_cancelling(p_lease interval)
        RETURNS integer
        LANGUAGE plpgsql SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
          v_extractions integer;
          v_documents integer;
        BEGIN
          UPDATE public.fact_extractions
             SET status = 'cancelled', finished_at = now(), heartbeat_at = now()
           WHERE status = 'cancelling'
             AND coalesce(heartbeat_at, cancel_requested_at, created_at) < now() - p_lease;
          GET DIAGNOSTICS v_extractions = ROW_COUNT;
          UPDATE public.ai_runs SET status = 'cancelled', finished_at = now()
           WHERE status = 'running' AND id IN (SELECT run_id FROM public.fact_extractions
                                               WHERE status = 'cancelled' AND run_id IS NOT NULL);
          UPDATE public.documents
             SET processing_status = 'cancelled', processing_heartbeat_at = now()
           WHERE processing_status = 'cancelling'
             AND coalesce(processing_heartbeat_at, cancel_requested_at, uploaded_at) < now() - p_lease;
          GET DIAGNOSTICS v_documents = ROW_COUNT;
          RETURN v_extractions + v_documents;
        END
        $$
        """
    )
    op.execute("REVOKE ALL ON FUNCTION app.settle_cancelling(interval) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION app.settle_cancelling(interval) TO app_user")
    op.execute("RESET ROLE")


def downgrade() -> None:
    op.execute("SET ROLE app_owner")
    op.execute("DROP FUNCTION IF EXISTS app.settle_cancelling(interval)")
    op.execute("UPDATE public.documents SET processing_status = 'failed' "
               "WHERE processing_status IN ('cancelling','cancelled')")
    op.execute("ALTER TABLE public.documents DROP CONSTRAINT IF EXISTS documents_processing_status_check")
    op.execute(f"ALTER TABLE public.documents ADD CONSTRAINT documents_processing_status_check "
               f"CHECK (processing_status IN ({OLD_DOCUMENT_STATUSES}))")
    op.execute("ALTER TABLE public.documents DROP COLUMN IF EXISTS cancel_requested_at, "
               "DROP COLUMN IF EXISTS cancel_requested_by")
    op.execute("UPDATE public.fact_extractions SET status = 'failed' WHERE status IN ('cancelling','cancelled')")
    op.execute("DROP INDEX IF EXISTS public.ux_fact_extractions_active_case")
    op.execute("CREATE UNIQUE INDEX ux_fact_extractions_active_case ON public.fact_extractions "
               "(case_id, document_id, content_hash) WHERE status IN ('running','paused_quota','succeeded','partial')")
    op.execute("ALTER TABLE public.fact_extractions DROP COLUMN IF EXISTS cancel_requested_at, "
               "DROP COLUMN IF EXISTS cancel_requested_by")
    op.execute("ALTER TABLE public.fact_extractions DROP CONSTRAINT IF EXISTS fact_extractions_status_check")
    op.execute(f"ALTER TABLE public.fact_extractions ADD CONSTRAINT fact_extractions_status_check "
               f"CHECK (status IN ({OLD_EXTRACTION_STATUSES}))")
    op.execute("RESET ROLE")
