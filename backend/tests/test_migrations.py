import subprocess
import sys
from pathlib import Path

import pytest


BACKEND_DIR = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.no_database


def test_migrations_generate_offline_sql_with_required_schema_and_auth_support() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head", "--sql"],
        cwd=BACKEND_DIR,
        capture_output=True,
        check=False,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    assert "CREATE EXTENSION IF NOT EXISTS vector" in result.stdout
    assert "CREATE EXTENSION IF NOT EXISTS pg_trgm" in result.stdout
    assert "CREATE EXTENSION IF NOT EXISTS citext" in result.stdout
    assert "CREATE POLICY lawyer_cases" in result.stdout
    assert "FORCE ROW LEVEL SECURITY" in result.stdout
    assert "CREATE FUNCTION app.lookup_login_user" in result.stdout
    assert "CREATE FUNCTION app.consume_login_attempt" in result.stdout
    assert "CREATE FUNCTION app.revoke_sessions" in result.stdout
    assert "CREATE TABLE public.audit_logs" in result.stdout


def test_migrations_supply_ids_for_legacy_client_profile_column() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head", "--sql"],
        cwd=BACKEND_DIR,
        capture_output=True,
        check=False,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    assert "column_name = 'client_id'" in result.stdout
    assert "SET DEFAULT gen_random_uuid()::text" in result.stdout


def test_client_ids_are_sequential_and_generated_by_the_database() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head", "--sql"],
        cwd=BACKEND_DIR,
        capture_output=True,
        check=False,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    assert "CREATE SEQUENCE IF NOT EXISTS public.client_profile_client_id_seq" in result.stdout
    assert "row_number() OVER (ORDER BY created_at, id)" in result.stdout
    assert "CREATE OR REPLACE FUNCTION app.next_client_code()" in result.stdout
    assert "SET DEFAULT app.next_client_code()" in result.stdout
    assert "CREATE UNIQUE INDEX ix_client_profiles_client_id" in result.stdout


def test_revision_ids_fit_alembic_version_column() -> None:
    """alembic_version.version_num is varchar(32); a longer ID fails only at apply time."""
    import re

    ids = [
        re.search(r'^revision = "([^"]+)"', path.read_text(encoding="utf-8"), re.M).group(1)
        for path in (BACKEND_DIR / "alembic" / "versions").glob("*.py")
    ]
    assert ids
    assert [i for i in ids if len(i) > 32] == []


def test_alembic_has_a_single_head() -> None:
    """Two branches that each add a migration from the same parent leave two heads, and
    `alembic upgrade head` then fails with "Multiple head revisions are present" (as it did on Neon).
    Fix with `alembic merge -m "merge heads" <head1> <head2>`."""
    from pathlib import Path

    from alembic.config import Config
    from alembic.script import ScriptDirectory

    backend = Path(__file__).resolve().parents[1]
    config = Config(str(backend / "alembic.ini"))
    config.set_main_option("script_location", str(backend / "alembic"))
    heads = ScriptDirectory.from_config(config).get_heads()
    assert len(heads) == 1, (
        f"Multiple Alembic heads: {sorted(heads)}. Run: alembic merge -m 'merge heads' {' '.join(sorted(heads))}")
