"""Client summaries as structured sections (case overview, status, hearings, client actions, next steps, law, notes).

client_summaries gains sections_bn / sections_en (jsonb, NULL for summaries written before this change: those are
shown as written, with a "regenerate" suggestion for the lawyer). sections_en is set later with the English text,
so app_user may update it. client_visible_updates gains sections / alt_sections, copied at approval, so the client
page and the PDF render the same sections. The flat body/body_bn text stays (built from the sections) for older
readers and the number check.

Revision ID: 0043_client_summary_sections
Revises: 0042_lawyer_profile_v2
Create Date: 2026-12-14
"""

from alembic import op

revision = "0043_client_summary_sections"
down_revision = "0042_lawyer_profile_v2"
branch_labels = None
depends_on = None

_OBJECT = "CHECK (jsonb_typeof({c}) = 'object')"


def upgrade() -> None:
    op.execute("SET ROLE app_owner")
    op.execute(
        f"""
        ALTER TABLE public.client_summaries
          ADD COLUMN sections_bn jsonb {_OBJECT.format(c="sections_bn")},
          ADD COLUMN sections_en jsonb {_OBJECT.format(c="sections_en")}
        """
    )
    op.execute("GRANT UPDATE (sections_en) ON public.client_summaries TO app_user")
    op.execute(
        f"""
        ALTER TABLE public.client_visible_updates
          ADD COLUMN sections jsonb {_OBJECT.format(c="sections")},
          ADD COLUMN alt_sections jsonb {_OBJECT.format(c="alt_sections")}
        """
    )
    op.execute("RESET ROLE")


def downgrade() -> None:
    op.execute("SET ROLE app_owner")
    op.execute("ALTER TABLE public.client_visible_updates DROP COLUMN alt_sections, DROP COLUMN sections")
    op.execute("REVOKE UPDATE (sections_en) ON public.client_summaries FROM app_user")
    op.execute("ALTER TABLE public.client_summaries DROP COLUMN sections_en, DROP COLUMN sections_bn")
    op.execute("RESET ROLE")
