"""Allow client creation on databases with the legacy required client_id column."""

from alembic import op

revision = "0028_legacy_client_id_default"
down_revision = "0027_user_rate_limits"
branch_labels = None
depends_on = None


_SET_DEFAULT = """
DO $$
BEGIN
  IF EXISTS (
    SELECT 1
    FROM information_schema.columns
    WHERE table_schema = 'public'
      AND table_name = 'client_profiles'
      AND column_name = 'client_id'
      AND column_default IS NULL
  ) THEN
    ALTER TABLE public.client_profiles
      ALTER COLUMN client_id SET DEFAULT gen_random_uuid()::text;
  END IF;
END
$$;
"""


def upgrade() -> None:
    op.execute("SET ROLE app_owner")
    op.execute(_SET_DEFAULT)
    op.execute("RESET ROLE")


def downgrade() -> None:
    """Keep the compatibility default so older schemas remain writable."""
