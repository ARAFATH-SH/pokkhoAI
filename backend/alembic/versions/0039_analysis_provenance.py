"""Analysis provenance: the exact inputs of each analysis version.

case_analyses gains
  hearing_id / hearing_update_id  the latest hearing (and its update) the version was based on;
  document_ids                    documents the confirmed facts came from (page sources);
  selection                       the lawyer's optional filter ({"document_ids": [...], "hearing_ids": [...]}),
                                  NULL = all confirmed facts.
fact_ids and fact_set_hash (the facts hash) already exist. A strategy version reads these through its
analysis_id, so strategy_trees needs no new column. The model of each version stays in ai_runs.model.

Existing rows keep NULL / empty values: the UI shows what is known and never invents a hearing.
Mock-origin rows (origin = 'ai_mock') are kept as history; the UI labels them "Old mock output".

Revision ID: 0039_analysis_provenance
Revises: 0038_reconcile_documents_schema
Create Date: 2026-12-14
"""

from alembic import op

revision = "0039_analysis_provenance"
down_revision = "0038_reconcile_documents_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("SET ROLE app_owner")
    op.execute(
        """
        ALTER TABLE public.case_analyses
          ADD COLUMN hearing_id        uuid REFERENCES public.hearings(id),
          ADD COLUMN hearing_update_id uuid REFERENCES public.hearing_updates(id),
          ADD COLUMN document_ids      uuid[] NOT NULL DEFAULT '{}',
          ADD COLUMN selection         jsonb CHECK (selection IS NULL OR jsonb_typeof(selection) = 'object')
        """
    )
    op.execute("RESET ROLE")


def downgrade() -> None:
    op.execute("SET ROLE app_owner")
    op.execute(
        "ALTER TABLE public.case_analyses DROP COLUMN selection, DROP COLUMN document_ids, "
        "DROP COLUMN hearing_update_id, DROP COLUMN hearing_id"
    )
    op.execute("RESET ROLE")
