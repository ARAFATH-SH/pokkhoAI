"""LLM token usage, result cache, per-organization token budgets, extracted page hashes.

llm_usage            one row per provider attempt or cache hit (no content): feature, provider, model,
                     input/output/cached tokens, latency, status (ok / failed / cache_hit), saved tokens.
llm_result_cache     validated structured answers keyed by sha256(feature, normalized input, model chain,
                     prompt version), per organization; insert-only.
org_token_budgets    optional per-organization daily/monthly token limits (otherwise the
                     ORG_DAILY_TOKEN_BUDGET / ORG_MONTHLY_TOKEN_BUDGET settings); set by a platform admin
                     through app.set_token_budget.
extracted_page_hashes  sha256 of every page text already sent for fact extraction in a case, so an
                     unchanged page (re-upload, re-OCR, new document version) is never extracted twice.

All tables: row level security, organization members only; app.llm_usage_report() is admin only.

Revision ID: 0040_llm_usage_and_cache
Revises: 0039_analysis_provenance
Create Date: 2026-12-14
"""

from alembic import op

revision = "0040_llm_usage_and_cache"
down_revision = "0039_analysis_provenance"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("SET ROLE app_owner")
    op.execute(
        """
        CREATE TABLE public.llm_usage (
          id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          organization_id uuid NOT NULL REFERENCES public.organizations(id),
          case_id         uuid REFERENCES public.cases(id),
          user_id         uuid REFERENCES public.users(id),
          feature         text NOT NULL CHECK (length(feature) BETWEEN 1 AND 64),
          provider        text NOT NULL CHECK (length(provider) <= 64),
          model           text CHECK (length(model) <= 200),
          status          text NOT NULL CHECK (status IN ('ok','failed','cache_hit')),
          reason          text CHECK (length(reason) <= 120),
          input_tokens    integer NOT NULL DEFAULT 0 CHECK (input_tokens >= 0),
          output_tokens   integer NOT NULL DEFAULT 0 CHECK (output_tokens >= 0),
          cached_tokens   integer NOT NULL DEFAULT 0 CHECK (cached_tokens >= 0),
          saved_tokens    integer NOT NULL DEFAULT 0 CHECK (saved_tokens >= 0),
          estimated       boolean NOT NULL DEFAULT false,
          latency_ms      integer NOT NULL DEFAULT 0 CHECK (latency_ms >= 0),
          created_at      timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE INDEX llm_usage_org_time ON public.llm_usage (organization_id, created_at)")
    op.execute(
        """
        CREATE TABLE public.llm_result_cache (
          id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          organization_id uuid NOT NULL REFERENCES public.organizations(id),
          case_id         uuid REFERENCES public.cases(id),
          feature         text NOT NULL CHECK (length(feature) BETWEEN 1 AND 64),
          cache_key       text NOT NULL CHECK (length(cache_key) = 64),
          prompt_version  text NOT NULL,
          provider        text NOT NULL,
          model           text,
          result          jsonb NOT NULL,
          output_tokens   integer NOT NULL DEFAULT 0,
          input_tokens    integer NOT NULL DEFAULT 0,
          created_at      timestamptz NOT NULL DEFAULT now(),
          UNIQUE (organization_id, cache_key)
        )
        """
    )
    op.execute(
        """
        CREATE TABLE public.org_token_budgets (
          organization_id uuid PRIMARY KEY REFERENCES public.organizations(id),
          daily_tokens    bigint CHECK (daily_tokens IS NULL OR daily_tokens >= 0),
          monthly_tokens  bigint CHECK (monthly_tokens IS NULL OR monthly_tokens >= 0),
          updated_by      uuid REFERENCES public.users(id),
          updated_at      timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        """
        CREATE TABLE public.extracted_page_hashes (
          case_id         uuid NOT NULL REFERENCES public.cases(id),
          organization_id uuid NOT NULL REFERENCES public.organizations(id),
          text_hash       text NOT NULL CHECK (length(text_hash) = 64),
          extraction_id   uuid NOT NULL,
          created_at      timestamptz NOT NULL DEFAULT now(),
          PRIMARY KEY (case_id, text_hash)
        )
        """
    )
    # Usage counts and budgets: any member of the organization. Cached answers and page hashes carry case
    # content: only lawyers on that case (Rule 7), like the case's own tables.
    case_scoped = "app.is_org_member(organization_id) AND (case_id IS NULL OR app.is_lawyer_member(case_id))"
    org_scoped = "app.is_org_member(organization_id)"
    policy = {"llm_usage": org_scoped, "org_token_budgets": org_scoped,
              "llm_result_cache": case_scoped, "extracted_page_hashes": case_scoped}
    for table, rule in policy.items():
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE public.{table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY {table}_member_read ON public.{table} FOR SELECT TO app_user USING ({rule})")
    for table in ("llm_usage", "llm_result_cache", "extracted_page_hashes"):
        op.execute(f"CREATE POLICY {table}_member_insert ON public.{table} FOR INSERT TO app_user "
                   f"WITH CHECK ({policy[table]})")
        op.execute(f"GRANT SELECT, INSERT ON public.{table} TO app_user")
    op.execute("GRANT SELECT ON public.org_token_budgets TO app_user")
    op.execute(
        """
        CREATE FUNCTION app.set_token_budget(p_organization uuid, p_daily bigint, p_monthly bigint)
        RETURNS void LANGUAGE plpgsql SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        BEGIN
          IF NOT EXISTS (SELECT 1 FROM public.users u WHERE u.id = app.current_user_id() AND u.role = 'admin'
                                                  AND u.status = 'active') THEN
            RAISE EXCEPTION 'admin only' USING ERRCODE = '42501';
          END IF;
          INSERT INTO public.org_token_budgets (organization_id, daily_tokens, monthly_tokens, updated_by, updated_at)
          VALUES (p_organization, p_daily, p_monthly, app.current_user_id(), now())
          ON CONFLICT (organization_id) DO UPDATE
            SET daily_tokens = EXCLUDED.daily_tokens, monthly_tokens = EXCLUDED.monthly_tokens,
                updated_by = EXCLUDED.updated_by, updated_at = now();
        END
        $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION app.llm_usage_report(p_since timestamptz)
        RETURNS TABLE (organization_id uuid, organization_name text, day date, feature text,
                       calls bigint, failed bigint, cache_hits bigint, input_tokens bigint,
                       output_tokens bigint, cached_tokens bigint, saved_tokens bigint, avg_latency_ms bigint)
        LANGUAGE plpgsql STABLE SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        BEGIN
          IF NOT EXISTS (SELECT 1 FROM public.users u WHERE u.id = app.current_user_id() AND u.role = 'admin'
                                                  AND u.status = 'active') THEN
            RAISE EXCEPTION 'admin only' USING ERRCODE = '42501';
          END IF;
          RETURN QUERY
            SELECT l.organization_id, o.name, (l.created_at AT TIME ZONE 'Asia/Dhaka')::date, l.feature,
                   count(*) FILTER (WHERE l.status = 'ok'), count(*) FILTER (WHERE l.status = 'failed'),
                   count(*) FILTER (WHERE l.status = 'cache_hit'),
                   coalesce(sum(l.input_tokens), 0)::bigint, coalesce(sum(l.output_tokens), 0)::bigint,
                   coalesce(sum(l.cached_tokens), 0)::bigint, coalesce(sum(l.saved_tokens), 0)::bigint,
                   coalesce(avg(l.latency_ms) FILTER (WHERE l.status = 'ok'), 0)::bigint
            FROM public.llm_usage l JOIN public.organizations o ON o.id = l.organization_id
            WHERE l.created_at >= p_since
            GROUP BY 1, 2, 3, 4;
        END
        $$
        """
    )
    for fn in ("app.set_token_budget(uuid, bigint, bigint)", "app.llm_usage_report(timestamptz)"):
        op.execute(f"REVOKE ALL ON FUNCTION {fn} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {fn} TO app_user")
    op.execute("SELECT app.ensure_owner_policies()")  # app_owner without BYPASSRLS (Neon; 0019)
    op.execute("RESET ROLE")


def downgrade() -> None:
    op.execute("SET ROLE app_owner")
    op.execute("DROP FUNCTION app.llm_usage_report(timestamptz)")
    op.execute("DROP FUNCTION app.set_token_budget(uuid, bigint, bigint)")
    for table in ("extracted_page_hashes", "org_token_budgets", "llm_result_cache", "llm_usage"):
        op.execute(f"DROP TABLE public.{table}")
    op.execute("RESET ROLE")
