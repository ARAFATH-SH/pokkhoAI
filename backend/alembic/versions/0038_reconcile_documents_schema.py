"""Reconcile the documents schema after the two migration lines were merged (0037_merge_upload_delete).

The upload line (0035_upload_intents) and the cancel/delete line (0036_document_delete) branched from
0033_huge_documents and were developed apart; 0037_merge_upload_delete only joined the graph. This revision
makes the two places where they touch the same schema object correct whatever order they ran in:

* documents.processing_status CHECK: 0035_upload_intents allows pending_upload and rejected,
  0035_cancel_extraction allows cancelling and cancelled. Whichever ran last would have dropped the other's
  values. The merged list allows all of them.
* The (case_id, sha256) duplicate rule: 0034_documents_unique_per_case guarantees a unique index on exactly
  those columns, 0036_document_delete replaces it with a partial index over live documents (so a deleted
  document's file can be uploaded again). This revision removes any full (non-partial) unique index or
  constraint on (case_id, sha256) and makes sure the partial one exists, whatever order the two lines ran in.

Safe to run on a database that has one line, the other, or neither applied. Downgrade leaves the (wider)
constraint and the partial index in place: both lines' own downgrades reset what they own.

Revision ID: 0038_reconcile_documents_schema
Revises: 0037_merge_upload_delete
"""

from alembic import op

revision = "0038_reconcile_documents_schema"
down_revision = "0037_merge_upload_delete"
branch_labels = None
depends_on = None

STATUSES = ("pending_upload", "queued", "processing", "cancelling", "cancelled", "ready", "needs_review",
            "failed", "deleted", "rejected")

DROP_FULL_UNIQUE_SQL = """
DO $$
DECLARE
  r record;
BEGIN
  FOR r IN
    SELECT i.indexrelid::regclass AS index_name, c.conname
    FROM pg_index i
    JOIN pg_class t ON t.oid = i.indrelid
    JOIN pg_namespace n ON n.oid = t.relnamespace
    LEFT JOIN pg_constraint c ON c.conindid = i.indexrelid AND c.contype = 'u'
    WHERE n.nspname = 'public' AND t.relname = 'documents' AND i.indisunique AND NOT i.indisprimary
      AND i.indpred IS NULL
      AND (SELECT array_agg(a.attname::text ORDER BY a.attname::text) FROM pg_attribute a
           WHERE a.attrelid = t.oid AND a.attnum = ANY (i.indkey)) = ARRAY['case_id', 'sha256']
  LOOP
    IF r.conname IS NOT NULL THEN
      EXECUTE format('ALTER TABLE public.documents DROP CONSTRAINT %I', r.conname);
    ELSE
      EXECUTE format('DROP INDEX %s', r.index_name);
    END IF;
  END LOOP;
END
$$
"""


def upgrade() -> None:
    op.execute("SET ROLE app_owner")
    values = ",".join(f"'{status}'" for status in STATUSES)
    op.execute("ALTER TABLE public.documents DROP CONSTRAINT IF EXISTS documents_processing_status_check")
    op.execute("ALTER TABLE public.documents ADD CONSTRAINT documents_processing_status_check "
               f"CHECK (processing_status IN ({values}))")
    op.execute(DROP_FULL_UNIQUE_SQL)
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_documents_case_sha256_live ON public.documents "
               "(case_id, sha256) WHERE deleted_at IS NULL")
    op.execute("RESET ROLE")


def downgrade() -> None:
    pass  # the merged constraint is a superset of both lines'; each line's downgrade resets what it owns
