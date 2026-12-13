"""Use sequential, human-readable client IDs while retaining UUID primary keys."""

from alembic import op

revision = "0029_sequential_client_codes"
down_revision = "0028_legacy_client_id_default"
branch_labels = None
depends_on = None


_NEXT_CLIENT_CODE = """
CREATE OR REPLACE FUNCTION app.next_client_code()
RETURNS text
LANGUAGE plpgsql
VOLATILE
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
DECLARE
  sequence_value bigint := nextval('public.client_profile_client_id_seq'::regclass);
BEGIN
  RETURN 'CL-' || lpad(
    sequence_value::text,
    greatest(4, length(sequence_value::text)),
    '0'
  );
END
$$
"""


def upgrade() -> None:
    op.execute("SET ROLE app_owner")
    op.execute(
        "ALTER TABLE public.client_profiles "
        "ADD COLUMN IF NOT EXISTS client_id text"
    )
    op.execute(
        "CREATE SEQUENCE IF NOT EXISTS public.client_profile_client_id_seq"
    )
    op.execute("DROP INDEX IF EXISTS public.ix_client_profiles_client_id")
    op.execute(
        "ALTER TABLE public.client_profiles "
        "ALTER COLUMN client_id DROP DEFAULT"
    )
    # Re-runnable: rows that already hold a CL-#### code keep it; only NULL or legacy
    # (uuid-style) values are numbered, continuing after the highest existing code.
    op.execute(
        """
        WITH base AS (
          SELECT coalesce(max(substr(client_id, 4)::bigint), 0) AS top
          FROM public.client_profiles
          WHERE client_id ~ '^CL-[0-9]+$'
        ),
        numbered AS (
          SELECT cp.id, base.top + row_number() OVER (ORDER BY cp.created_at, cp.id) AS number
          FROM public.client_profiles AS cp, base
          WHERE cp.client_id IS NULL OR cp.client_id !~ '^CL-[0-9]+$'
        )
        UPDATE public.client_profiles AS cp
        SET client_id = 'CL-' || lpad(
          numbered.number::text,
          greatest(4, length(numbered.number::text)),
          '0'
        )
        FROM numbered
        WHERE cp.id = numbered.id
        """
    )
    op.execute(
        """
        SELECT setval(
          'public.client_profile_client_id_seq'::regclass,
          greatest(coalesce(max(substr(client_id, 4)::bigint), 0), 1),
          coalesce(max(substr(client_id, 4)::bigint), 0) > 0
        )
        FROM public.client_profiles
        """
    )
    op.execute(_NEXT_CLIENT_CODE)
    op.execute(
        "ALTER TABLE public.client_profiles "
        "ALTER COLUMN client_id SET DEFAULT app.next_client_code()"
    )
    op.execute(
        "ALTER TABLE public.client_profiles "
        "ALTER COLUMN client_id SET NOT NULL"
    )
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS ix_client_profiles_client_id "
        "ON public.client_profiles (client_id)"
    )
    op.execute(
        "ALTER SEQUENCE public.client_profile_client_id_seq "
        "OWNED BY public.client_profiles.client_id"
    )
    op.execute("REVOKE ALL ON FUNCTION app.next_client_code() FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION app.next_client_code() TO app_user")
    op.execute("RESET ROLE")


def downgrade() -> None:
    """Keep assigned client IDs stable if application code is rolled back."""
