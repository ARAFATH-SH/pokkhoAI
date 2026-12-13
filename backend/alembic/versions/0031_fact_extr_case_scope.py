"""Scope the one-extraction-per-document-version lock explicitly to the case.

documents.id is already unique per upload and fact_extractions has a composite foreign key
(document_id, case_id), so the same file in two cases was never one lock. This makes the
rule explicit in the index itself: at most one running-or-succeeded extraction per
(case_id, document_id, content_hash). Nothing is keyed by file content alone.

Revision ID: 0031_fact_extr_case_scope
Revises: 0030_fact_extractions
"""

from alembic import op

revision = "0031_fact_extr_case_scope"
down_revision = "0030_fact_extractions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("SET ROLE app_owner")
    op.execute("DROP INDEX IF EXISTS public.ux_fact_extractions_active")
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS ux_fact_extractions_active_case "
        "ON public.fact_extractions (case_id, document_id, content_hash) "
        "WHERE status IN ('running','succeeded')"
    )
    op.execute("RESET ROLE")


def downgrade() -> None:
    op.execute("SET ROLE app_owner")
    op.execute("DROP INDEX IF EXISTS public.ux_fact_extractions_active_case")
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS ux_fact_extractions_active "
        "ON public.fact_extractions (document_id, content_hash) WHERE status IN ('running','succeeded')"
    )
    op.execute("RESET ROLE")
