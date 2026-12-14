"""Lawyer "Today / Priorities" workspace: tasks, deadlines, digest notifications, dashboard indexes.

lawyer_tasks      cross-case task list. source 'reassessment' rows are copied from a hearing
                  reassessment's task list (diff->'tasks'); 'manual' rows are typed by a lawyer.
                  status open -> done (and back: undo); 'superseded' when a newer reassessment of the
                  same case no longer lists the task. Every change is audit-logged by the API.
case_deadlines    court-order deadlines. A lawyer-entered deadline is 'confirmed' at once. A date found in
                  the order text by code (never by the LLM, never a limitation period) is a 'draft' until the
                  lawyer confirms it (Rule 5); only confirmed deadlines count in scoring and the digest.
notifications     gains dedupe_key (one daily digest per lawyer per Dhaka day) and data (structured
                  counts, so the UI renders the digest in Bangla or English).
app.digest_recipients(day)  SECURITY DEFINER: active lawyers with an active case and no digest for `day`;
                  answers only sessions without a user context (the worker), never a request.
notifications     UPDATE narrowed to read_at (content, data and dedupe_key are written once).
                  Returns user ids only; the worker then builds each digest inside that lawyer's own RLS
                  context.
Indexes for the single aggregated dashboard query: confirmed hearings by date, deadlines and tasks by
case and date, published client updates by case. case_members (user_id, status) exists since 0001.

Backfill: open tasks from each case's latest reassessment.

Revision ID: 0044_priority_dashboard
Revises: 0043_client_summary_sections
Create Date: 2026-12-14
"""

from alembic import op

revision = "0044_priority_dashboard"
down_revision = "0043_client_summary_sections"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("SET ROLE app_owner")
    op.execute(
        """
        CREATE TABLE public.lawyer_tasks (
          id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          case_id           uuid NOT NULL REFERENCES public.cases(id),
          organization_id   uuid NOT NULL,
          title             text NOT NULL CHECK (length(title) BETWEEN 1 AND 500),
          due_date          date,
          source            text NOT NULL CHECK (source IN ('reassessment','manual')),
          reassessment_id   uuid REFERENCES public.case_reassessments(id),
          status            text NOT NULL DEFAULT 'open' CHECK (status IN ('open','done','superseded')),
          completed_by      uuid REFERENCES public.users(id),
          completed_at      timestamptz,
          created_by        uuid NOT NULL REFERENCES public.users(id),
          created_at        timestamptz NOT NULL DEFAULT now(),
          updated_at        timestamptz NOT NULL DEFAULT now(),
          CHECK ((source = 'reassessment') = (reassessment_id IS NOT NULL)),
          CHECK ((status = 'done') = (completed_at IS NOT NULL AND completed_by IS NOT NULL)),
          CONSTRAINT fk_lawyer_tasks_case_org FOREIGN KEY (case_id, organization_id)
            REFERENCES public.cases(id, organization_id)
        )
        """
    )
    op.execute("CREATE INDEX ix_lawyer_tasks_case_open ON public.lawyer_tasks (case_id, due_date) "
               "WHERE status = 'open'")
    op.execute(
        """
        CREATE TABLE public.case_deadlines (
          id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          case_id           uuid NOT NULL REFERENCES public.cases(id),
          organization_id   uuid NOT NULL,
          title             text NOT NULL CHECK (length(title) BETWEEN 1 AND 300),
          due_date          date NOT NULL,
          source            text NOT NULL CHECK (source IN ('court_order','order_text_suggestion')),
          status            text NOT NULL CHECK (status IN ('draft','confirmed','done','dismissed')),
          hearing_update_id uuid REFERENCES public.hearing_updates(id),
          confirmed_by      uuid REFERENCES public.users(id),
          confirmed_at      timestamptz,
          completed_at      timestamptz,
          created_by        uuid NOT NULL REFERENCES public.users(id),
          created_at        timestamptz NOT NULL DEFAULT now(),
          updated_at        timestamptz NOT NULL DEFAULT now(),
          CHECK (status <> 'draft' OR source = 'order_text_suggestion'),
          CHECK ((status IN ('confirmed','done')) = (confirmed_by IS NOT NULL AND confirmed_at IS NOT NULL)
                 OR status = 'dismissed'),
          CHECK ((status = 'done') = (completed_at IS NOT NULL)),
          CONSTRAINT fk_case_deadlines_case_org FOREIGN KEY (case_id, organization_id)
            REFERENCES public.cases(id, organization_id)
        )
        """
    )
    op.execute("CREATE INDEX ix_case_deadlines_case_due ON public.case_deadlines (case_id, due_date) "
               "WHERE status IN ('draft','confirmed')")
    op.execute("CREATE INDEX ix_hearings_confirmed_date ON public.hearings (scheduled_at, case_id) "
               "WHERE date_status = 'confirmed'")
    op.execute("CREATE INDEX ix_hearings_case_date ON public.hearings (case_id, scheduled_at)")
    op.execute("CREATE INDEX ix_client_updates_case_published ON public.client_visible_updates "
               "(case_id, published_at) WHERE status = 'published'")
    op.execute("CREATE INDEX ix_case_reassessments_case_created ON public.case_reassessments "
               "(case_id, created_at DESC)")

    for table in ("lawyer_tasks", "case_deadlines"):
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE public.{table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY {table}_lawyer_read ON public.{table} FOR SELECT TO app_user "
                   "USING (app.is_lawyer_member(case_id))")
        op.execute(f"CREATE POLICY {table}_lawyer_insert ON public.{table} FOR INSERT TO app_user "
                   "WITH CHECK (app.is_lawyer_member(case_id) AND created_by = app.current_user_id())")
        op.execute(f"CREATE POLICY {table}_lawyer_update ON public.{table} FOR UPDATE TO app_user "
                   "USING (app.is_lawyer_member(case_id)) WITH CHECK (app.is_lawyer_member(case_id))")
        op.execute(f"GRANT SELECT, INSERT ON public.{table} TO app_user")
    op.execute("GRANT UPDATE (status, due_date, completed_by, completed_at, updated_at) "
               "ON public.lawyer_tasks TO app_user")
    op.execute("GRANT UPDATE (title, due_date, status, confirmed_by, confirmed_at, completed_at, updated_at) "
               "ON public.case_deadlines TO app_user")

    op.execute("ALTER TABLE public.notifications ADD COLUMN dedupe_key text "
               "CHECK (dedupe_key IS NULL OR length(dedupe_key) <= 100)")
    op.execute("ALTER TABLE public.notifications ADD COLUMN data jsonb NOT NULL DEFAULT '{}'::jsonb "
               "CHECK (jsonb_typeof(data) = 'object')")
    op.execute("CREATE UNIQUE INDEX ux_notifications_user_dedupe ON public.notifications (user_id, dedupe_key) "
               "WHERE dedupe_key IS NOT NULL")
    # app_user may only mark its own notifications read; content, data and dedupe_key stay as written.
    op.execute("REVOKE UPDATE ON public.notifications FROM app_user")
    op.execute("GRANT UPDATE (read_at) ON public.notifications TO app_user")
    op.execute("CREATE INDEX ix_notifications_user_unread ON public.notifications (user_id, created_at DESC) "
               "WHERE read_at IS NULL")

    op.execute(
        """
        CREATE FUNCTION app.digest_recipients(p_day date) RETURNS SETOF uuid
        LANGUAGE sql STABLE SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
          SELECT u.id FROM public.users u
          WHERE app.current_user_id() IS NULL  -- worker sessions only; a request always carries a user
            AND u.role = 'lawyer' AND u.status = 'active'
            AND EXISTS (SELECT 1 FROM public.case_members m JOIN public.cases c ON c.id = m.case_id
                        WHERE m.user_id = u.id AND m.status = 'active'
                          AND m.role IN ('lead_lawyer','team_lawyer','assistant')
                          AND c.status <> 'closed' AND c.archived_at IS NULL)
            AND NOT EXISTS (SELECT 1 FROM public.notifications n
                            WHERE n.user_id = u.id AND n.dedupe_key = 'digest:' || p_day::text)
          ORDER BY u.id
        $$
        """
    )
    op.execute("REVOKE ALL ON FUNCTION app.digest_recipients(date) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION app.digest_recipients(date) TO app_user")
    op.execute("SELECT app.ensure_owner_policies()")  # app_owner without BYPASSRLS (Neon; 0019)

    # Open tasks from each case's latest reassessment (older lists were superseded by it).
    op.execute(
        """
        INSERT INTO public.lawyer_tasks (case_id, organization_id, title, source, reassessment_id, created_by,
                                         created_at, updated_at)
        SELECT r.case_id, r.organization_id, left(t.title, 500), 'reassessment', r.id, r.created_by,
               r.created_at, r.created_at
        FROM (SELECT DISTINCT ON (case_id) * FROM public.case_reassessments
              ORDER BY case_id, created_at DESC, id DESC) r
        CROSS JOIN LATERAL jsonb_array_elements_text(COALESCE(r.diff -> 'tasks', '[]'::jsonb)) AS t(title)
        WHERE length(btrim(t.title)) > 0
        """
    )
    op.execute("RESET ROLE")


def downgrade() -> None:
    op.execute("SET ROLE app_owner")
    op.execute("DROP FUNCTION IF EXISTS app.digest_recipients(date)")
    op.execute("DROP INDEX IF EXISTS public.ix_notifications_user_unread")
    op.execute("DROP INDEX IF EXISTS public.ux_notifications_user_dedupe")
    op.execute("REVOKE UPDATE (read_at) ON public.notifications FROM app_user")
    op.execute("GRANT UPDATE ON public.notifications TO app_user")
    op.execute("ALTER TABLE public.notifications DROP COLUMN IF EXISTS data")
    op.execute("ALTER TABLE public.notifications DROP COLUMN IF EXISTS dedupe_key")
    for index in ("ix_case_reassessments_case_created", "ix_client_updates_case_published",
                  "ix_hearings_case_date", "ix_hearings_confirmed_date"):
        op.execute(f"DROP INDEX IF EXISTS public.{index}")
    op.execute("DROP TABLE IF EXISTS public.case_deadlines")
    op.execute("DROP TABLE IF EXISTS public.lawyer_tasks")
    op.execute("RESET ROLE")
