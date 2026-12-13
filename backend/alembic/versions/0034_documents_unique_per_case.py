"""Documents are unique per case, never across cases.

The duplicate rule is UNIQUE (case_id, sha256). A database whose schema drifted from the migrations
(a hand-made index in Neon, for example a unique index on sha256 alone or on storage_key) would answer
a first upload of a file that exists in another case with a conflict. This migration drops every
unique index or constraint on public.documents that contains sha256 without case_id, and makes sure
the per-case one exists. It is safe to run more than once and changes nothing on a database that
already matches 0013.

Revision ID: 0034_documents_unique_per_case
Revises: 0033_huge_documents
"""

from alembic import op

revision = "0034_documents_unique_per_case"
down_revision = "0033_huge_documents"
branch_labels = None
depends_on = None

FIX_SQL = """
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
      AND EXISTS (SELECT 1 FROM pg_attribute a WHERE a.attrelid = t.oid AND a.attnum = ANY (i.indkey)
                  AND a.attname = 'sha256')
      AND NOT EXISTS (SELECT 1 FROM pg_attribute a WHERE a.attrelid = t.oid AND a.attnum = ANY (i.indkey)
                      AND a.attname = 'case_id')
  LOOP
    IF r.conname IS NOT NULL THEN
      EXECUTE format('ALTER TABLE public.documents DROP CONSTRAINT %I', r.conname);
    ELSE
      EXECUTE format('DROP INDEX %s', r.index_name);
    END IF;
  END LOOP;
  IF NOT EXISTS (
    SELECT 1 FROM pg_index i
    JOIN pg_class t ON t.oid = i.indrelid
    JOIN pg_namespace n ON n.oid = t.relnamespace
    WHERE n.nspname = 'public' AND t.relname = 'documents' AND i.indisunique
      AND (SELECT array_agg(a.attname::text ORDER BY a.attname::text) FROM pg_attribute a
           WHERE a.attrelid = t.oid AND a.attnum = ANY (i.indkey)) = ARRAY['case_id', 'sha256']
  ) THEN
    CREATE UNIQUE INDEX ux_documents_case_sha256 ON public.documents (case_id, sha256);
  END IF;
END
$$
"""


def upgrade() -> None:
    op.execute("SET ROLE app_owner")
    op.execute(FIX_SQL)
    op.execute("RESET ROLE")


def downgrade() -> None:
    pass  # nothing to restore: the dropped indexes were never part of the schema
