"""Direct-to-storage uploads: pending documents, rejection reasons, expiry of unfinished uploads.

documents.processing_status: new values 'pending_upload' (an upload-intent was issued, the file is on its
  way to object storage) and 'rejected' (finalize refused it; the object is deleted).
documents.sha256 is nullable: it is only known at finalize, once the stored object has been hashed
  (UNIQUE (case_id, sha256) ignores NULLs, so pending rows never collide).
documents.upload_expires_at / rejection_code: when the presigned URL stops working, and why a finalize
  refused the file (a code, never file content).
app.expire_pending_uploads(p_older_than): SECURITY DEFINER; marks pending uploads older than the limit
  (1 hour by default in the app) 'rejected' with code upload_expired and returns their storage keys so the
  worker can delete the objects.

Revision ID: 0035_upload_intents
Revises: 0034_documents_unique_per_case
"""

from alembic import op

revision = "0035_upload_intents"
down_revision = "0034_documents_unique_per_case"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("SET ROLE app_owner")
    op.execute("ALTER TABLE public.documents ALTER COLUMN sha256 DROP NOT NULL")
    op.execute("ALTER TABLE public.documents DROP CONSTRAINT IF EXISTS documents_processing_status_check")
    op.execute(
        "ALTER TABLE public.documents ADD CONSTRAINT documents_processing_status_check CHECK "
        "(processing_status IN ('pending_upload','queued','processing','cancelling','cancelled','ready',"
        "'needs_review','failed','deleted','rejected'))"
    )
    op.execute(
        """
        ALTER TABLE public.documents
          ADD COLUMN IF NOT EXISTS upload_expires_at timestamptz,
          ADD COLUMN IF NOT EXISTS rejection_code text
        """
    )
    op.execute(
        "GRANT UPDATE (sha256, size_bytes, mime_type, page_count, scan_status, storage_key, "
        "upload_expires_at, rejection_code, processing_status, processing_error) "
        "ON public.documents TO app_user"
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION app.expire_pending_uploads(p_older_than interval)
        RETURNS TABLE (id uuid, case_id uuid, storage_key text)
        LANGUAGE plpgsql SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        BEGIN
          IF p_older_than IS NULL OR p_older_than < interval '5 minutes' THEN
            RAISE EXCEPTION 'older_than must be at least 5 minutes';
          END IF;
          RETURN QUERY
            UPDATE public.documents d
            SET processing_status = 'rejected', rejection_code = 'upload_expired'
            WHERE d.processing_status = 'pending_upload' AND d.uploaded_at < now() - p_older_than
            RETURNING d.id, d.case_id, d.storage_key;
        END
        $$
        """
    )
    op.execute("REVOKE ALL ON FUNCTION app.expire_pending_uploads(interval) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION app.expire_pending_uploads(interval) TO app_user")
    op.execute("RESET ROLE")


def downgrade() -> None:
    op.execute("SET ROLE app_owner")
    op.execute("DROP FUNCTION IF EXISTS app.expire_pending_uploads(interval)")
    op.execute("DELETE FROM public.documents WHERE processing_status IN ('pending_upload','rejected') "
               "AND NOT EXISTS (SELECT 1 FROM public.extracted_pages p WHERE p.document_id = documents.id)")
    op.execute("ALTER TABLE public.documents DROP CONSTRAINT IF EXISTS documents_processing_status_check")
    op.execute(
        "ALTER TABLE public.documents ADD CONSTRAINT documents_processing_status_check CHECK "
        "(processing_status IN ('cancelling','cancelled','pending_upload','queued','processing','ready',"
        "'needs_review','failed','deleted','rejected'))"
    )
    op.execute("ALTER TABLE public.documents DROP COLUMN IF EXISTS upload_expires_at, "
               "DROP COLUMN IF EXISTS rejection_code")
    op.execute("RESET ROLE")
