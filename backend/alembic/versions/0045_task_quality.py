"""Task quality: optional description, and the 'moved_to_analysis' status.

lawyer_tasks.description  optional detail; the UI shows it only when it adds to the title.
lawyer_tasks.status       gains 'moved_to_analysis': a reassessment item that is a legal element or
                          open fact, not an action (app.priorities.task_quality). Never deleted; set only
                          by the one-time cleanup `python -m app.priorities.cleanup_tasks` (dry-run default).

Revision ID: 0045_task_quality
Revises: 0044_priority_dashboard
Create Date: 2026-12-14
"""

from alembic import op

revision = "0045_task_quality"
down_revision = "0044_priority_dashboard"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("SET ROLE app_owner")
    op.execute("ALTER TABLE public.lawyer_tasks ADD COLUMN description text "
               "CHECK (description IS NULL OR length(description) BETWEEN 1 AND 2000)")
    op.execute("ALTER TABLE public.lawyer_tasks DROP CONSTRAINT lawyer_tasks_status_check")
    op.execute("ALTER TABLE public.lawyer_tasks ADD CONSTRAINT lawyer_tasks_status_check "
               "CHECK (status IN ('open','done','superseded','moved_to_analysis'))")
    op.execute("RESET ROLE")


def downgrade() -> None:
    op.execute("SET ROLE app_owner")
    op.execute("UPDATE public.lawyer_tasks SET status = 'superseded' WHERE status = 'moved_to_analysis'")
    op.execute("ALTER TABLE public.lawyer_tasks DROP CONSTRAINT lawyer_tasks_status_check")
    op.execute("ALTER TABLE public.lawyer_tasks ADD CONSTRAINT lawyer_tasks_status_check "
               "CHECK (status IN ('open','done','superseded'))")
    op.execute("ALTER TABLE public.lawyer_tasks DROP COLUMN description")
    op.execute("RESET ROLE")
