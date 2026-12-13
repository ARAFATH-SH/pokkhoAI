"""Soft delete of documents.

documents.deleted_by / storage_deleted_at; app_user may now set deleted_at, deleted_by and
storage_deleted_at (no DELETE grant: the row, its pages and the audit trail stay, so analyses that cited
the document remain explainable).
The (case_id, sha256) duplicate rule becomes a partial unique index over live documents only, so the same
file can be uploaded again after its document was deleted.
app.pending_storage_deletions / app.mark_storage_deleted: SECURITY DEFINER helpers for the worker, which
retries removing the stored object of deleted documents until it succeeds.

Also fixes POST /cases/{id}/members, which failed with "permission denied for table case_members": its
upsert (ON CONFLICT DO UPDATE) sets role and granted_by, but app_user could update only permissions,
status and revoked_at. Those two columns are granted now.

Revision ID: 0036_document_delete
Revises: 0035_cancel_extraction
"""

from alembic import op

revision = "0036_document_delete"
down_revision = "0035_cancel_extraction"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("SET ROLE app_owner")
    op.execute("ALTER TABLE public.documents ADD COLUMN IF NOT EXISTS deleted_by uuid REFERENCES public.users(id), "
               "ADD COLUMN IF NOT EXISTS storage_deleted_at timestamptz")
    op.execute("GRANT UPDATE (deleted_at, deleted_by, storage_deleted_at) ON public.documents TO app_user")
    op.execute("GRANT UPDATE (role, granted_by) ON public.case_members TO app_user")
    op.execute("ALTER TABLE public.documents DROP CONSTRAINT IF EXISTS documents_case_id_sha256_key")
    op.execute("DROP INDEX IF EXISTS public.ux_documents_case_sha256")
    op.execute("DROP INDEX IF EXISTS public.ux_documents_case_sha256_live")
    op.execute("CREATE UNIQUE INDEX ux_documents_case_sha256_live ON public.documents (case_id, sha256) "
               "WHERE deleted_at IS NULL")
    op.execute(
        """
        CREATE OR REPLACE FUNCTION app.pending_storage_deletions(p_limit integer)
        RETURNS TABLE (id uuid, storage_key text)
        LANGUAGE sql STABLE SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
          SELECT d.id, d.storage_key FROM public.documents d
          WHERE d.deleted_at IS NOT NULL AND d.storage_deleted_at IS NULL
          ORDER BY d.deleted_at LIMIT greatest(p_limit, 0)
        $$
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION app.mark_storage_deleted(p_id uuid)
        RETURNS void
        LANGUAGE sql SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
          UPDATE public.documents SET storage_deleted_at = now()
          WHERE id = p_id AND deleted_at IS NOT NULL AND storage_deleted_at IS NULL
        $$
        """
    )
    for signature in ("app.pending_storage_deletions(integer)", "app.mark_storage_deleted(uuid)"):
        op.execute(f"REVOKE ALL ON FUNCTION {signature} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {signature} TO app_user")
    op.execute("RESET ROLE")


def downgrade() -> None:
    op.execute("SET ROLE app_owner")
    op.execute("REVOKE UPDATE (role, granted_by) ON public.case_members FROM app_user")
    op.execute("DROP FUNCTION IF EXISTS app.mark_storage_deleted(uuid)")
    op.execute("DROP FUNCTION IF EXISTS app.pending_storage_deletions(integer)")
    op.execute("DROP INDEX IF EXISTS public.ux_documents_case_sha256_live")
    op.execute("ALTER TABLE public.documents ADD CONSTRAINT documents_case_id_sha256_key UNIQUE (case_id, sha256)")
    op.execute("ALTER TABLE public.documents DROP COLUMN IF EXISTS storage_deleted_at, "
               "DROP COLUMN IF EXISTS deleted_by")
    op.execute("RESET ROLE")
