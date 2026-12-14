"""AI client summaries (Bangla first), versioned; shared through client_visible_updates.

client_summaries  one row per version (insert-only content): the structured input (analysis version,
                  the strategy built from it, the latest hearing), the Bangla text, the optional English
                  text generated on demand from the SAME input, the number check, and the approval.
                  Lawyer case members only; the client never reads this table (Rule 8).
                  Updatable columns: the English text (generated later) and its number check, approval and sharing.
client_visible_updates gains summary_id and an optional second-language body (alt_body/alt_language),
                  so a client whose language is English can read the approved English text.

Revision ID: 0041_client_summaries
Revises: 0040_llm_usage_and_cache
Create Date: 2026-12-14
"""

from alembic import op

revision = "0041_client_summaries"
down_revision = "0040_llm_usage_and_cache"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("SET ROLE app_owner")
    op.execute(
        """
        CREATE TABLE public.client_summaries (
          id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          case_id           uuid NOT NULL REFERENCES public.cases(id),
          organization_id   uuid NOT NULL REFERENCES public.organizations(id),
          version           integer NOT NULL CHECK (version >= 1),
          supersedes_id     uuid REFERENCES public.client_summaries(id),
          analysis_id       uuid NOT NULL REFERENCES public.case_analyses(id),
          strategy_tree_id  uuid REFERENCES public.strategy_trees(id),
          hearing_id        uuid REFERENCES public.hearings(id),
          hearing_update_id uuid REFERENCES public.hearing_updates(id),
          input             jsonb NOT NULL CHECK (jsonb_typeof(input) = 'object'),
          input_hash        text NOT NULL CHECK (length(input_hash) = 64),
          title_bn          text NOT NULL CHECK (length(title_bn) BETWEEN 1 AND 300),
          body_bn           text NOT NULL CHECK (length(body_bn) BETWEEN 1 AND 20000),
          origin            text NOT NULL CHECK (origin IN ('ai','lawyer_edit')),
          provider          text,
          model             text,
          number_check      jsonb NOT NULL DEFAULT '{}'::jsonb,
          title_en          text CHECK (length(title_en) <= 300),
          body_en           text CHECK (length(body_en) <= 20000),
          en_provider       text,
          en_model          text,
          status            text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','shared')),
          share_english     boolean NOT NULL DEFAULT false,
          approved_by       uuid REFERENCES public.users(id),
          approved_at       timestamptz,
          client_update_id  uuid REFERENCES public.client_visible_updates(id),
          created_by        uuid NOT NULL REFERENCES public.users(id),
          created_at        timestamptz NOT NULL DEFAULT now(),
          UNIQUE (case_id, version),
          CONSTRAINT fk_client_summaries_case_org FOREIGN KEY (case_id, organization_id)
            REFERENCES public.cases(id, organization_id)
        )
        """
    )
    op.execute("ALTER TABLE public.client_summaries ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE public.client_summaries FORCE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY client_summaries_lawyer_read ON public.client_summaries FOR SELECT TO app_user "
               "USING (app.is_lawyer_member(case_id))")
    op.execute("CREATE POLICY client_summaries_lawyer_insert ON public.client_summaries FOR INSERT TO app_user "
               "WITH CHECK (app.is_lawyer_member(case_id) AND created_by = app.current_user_id())")
    op.execute("CREATE POLICY client_summaries_lawyer_update ON public.client_summaries FOR UPDATE TO app_user "
               "USING (app.is_lawyer_member(case_id)) WITH CHECK (app.is_lawyer_member(case_id))")
    op.execute("GRANT SELECT, INSERT ON public.client_summaries TO app_user")
    op.execute("GRANT UPDATE (title_en, body_en, en_provider, en_model, number_check, status, share_english, "
               "approved_by, approved_at, client_update_id) ON public.client_summaries TO app_user")
    op.execute(
        """
        ALTER TABLE public.client_visible_updates
          ADD COLUMN summary_id uuid REFERENCES public.client_summaries(id),
          ADD COLUMN alt_title text CHECK (length(alt_title) <= 300),
          ADD COLUMN alt_body text CHECK (length(alt_body) <= 20000),
          ADD COLUMN alt_language text CHECK (alt_language IN ('en','bn'))
        """
    )
    op.execute("SELECT app.ensure_owner_policies()")  # app_owner without BYPASSRLS (Neon; 0019)
    op.execute("RESET ROLE")


def downgrade() -> None:
    op.execute("SET ROLE app_owner")
    op.execute("ALTER TABLE public.client_visible_updates DROP COLUMN alt_language, DROP COLUMN alt_body, "
               "DROP COLUMN alt_title, DROP COLUMN summary_id")
    op.execute("DROP TABLE public.client_summaries")
    op.execute("RESET ROLE")
