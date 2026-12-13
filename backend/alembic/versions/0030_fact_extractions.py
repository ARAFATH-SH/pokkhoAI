"""One fact extraction per document version, plus a normalized hash on facts.

fact_extractions: one row per (document, content_hash) extraction attempt. content_hash is the
  SHA-256 of the document's current page versions, so a new page version (OCR correction) is a
  new document version and may be extracted again. A partial unique index allows at most one
  running-or-succeeded row per (document_id, content_hash): it is also the per-document lock
  that stops two clicks from running two extractions. A lawyer's explicit re-extract marks the
  old row superseded first. No DELETE grant; rows are history.
case_facts.normalized_hash: SHA-256 of the normalized statement plus its first source page,
  used to skip duplicates. Nullable (older facts have none); content is still never updated.

Revision ID: 0030_fact_extractions
Revises: 0029_sequential_client_codes
"""

from alembic import op

revision = "0030_fact_extractions"
down_revision = "0029_sequential_client_codes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("SET ROLE app_owner")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS public.fact_extractions (
          id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          case_id         uuid NOT NULL,
          organization_id uuid NOT NULL REFERENCES public.organizations(id),
          document_id     uuid NOT NULL,
          content_hash    bytea NOT NULL CHECK (octet_length(content_hash) = 32),
          run_id          uuid,
          status          text NOT NULL DEFAULT 'running'
                          CHECK (status IN ('running','succeeded','failed','superseded')),
          provider        text,
          model           text,
          pages_read      int NOT NULL DEFAULT 0,
          facts_created   int NOT NULL DEFAULT 0,
          facts_skipped   int NOT NULL DEFAULT 0,
          requested_by    uuid NOT NULL REFERENCES public.users(id),
          created_at      timestamptz NOT NULL DEFAULT now(),
          finished_at     timestamptz,
          FOREIGN KEY (document_id, case_id) REFERENCES public.documents(id, case_id),
          FOREIGN KEY (run_id, case_id) REFERENCES public.ai_runs(id, case_id)
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS ux_fact_extractions_active "
        "ON public.fact_extractions (document_id, content_hash) "
        "WHERE status IN ('running','succeeded')"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_fact_extractions_case ON public.fact_extractions (case_id, document_id)"
    )
    op.execute("ALTER TABLE public.fact_extractions ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE public.fact_extractions FORCE ROW LEVEL SECURITY")
    op.execute("DROP POLICY IF EXISTS fact_extractions_lawyer_read ON public.fact_extractions")
    op.execute(
        "CREATE POLICY fact_extractions_lawyer_read ON public.fact_extractions "
        "FOR SELECT TO app_user USING (app.is_lawyer_member(case_id))"
    )
    op.execute("DROP POLICY IF EXISTS fact_extractions_lawyer_insert ON public.fact_extractions")
    op.execute(
        "CREATE POLICY fact_extractions_lawyer_insert ON public.fact_extractions "
        "FOR INSERT TO app_user WITH CHECK (app.can_write_case(case_id))"
    )
    op.execute("DROP POLICY IF EXISTS fact_extractions_lawyer_update ON public.fact_extractions")
    op.execute(
        "CREATE POLICY fact_extractions_lawyer_update ON public.fact_extractions "
        "FOR UPDATE TO app_user USING (app.can_write_case(case_id)) WITH CHECK (app.can_write_case(case_id))"
    )
    op.execute("GRANT SELECT, INSERT ON public.fact_extractions TO app_user")
    op.execute(
        "GRANT UPDATE (run_id, status, provider, model, pages_read, facts_created, facts_skipped, finished_at) "
        "ON public.fact_extractions TO app_user"
    )

    op.execute("ALTER TABLE public.case_facts ADD COLUMN IF NOT EXISTS normalized_hash bytea")
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_case_facts_normalized_hash "
        "ON public.case_facts (case_id, normalized_hash) WHERE is_current"
    )
    op.execute("SELECT app.ensure_owner_policies()")
    op.execute("RESET ROLE")


def downgrade() -> None:
    op.execute("SET ROLE app_owner")
    op.execute("DROP INDEX IF EXISTS public.ix_case_facts_normalized_hash")
    op.execute("ALTER TABLE public.case_facts DROP COLUMN IF EXISTS normalized_hash")
    op.execute("DROP TABLE IF EXISTS public.fact_extractions")
    op.execute("RESET ROLE")
