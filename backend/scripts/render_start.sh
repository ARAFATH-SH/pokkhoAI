#!/bin/sh
# Render start command: bring the schema to head, then serve.
# Migrations run as app_owner (ALEMBIC_DATABASE_URL), never as the runtime app_user.
# If a migration fails the container exits, the health check fails, and Render keeps the
# previous release serving. SKIP_MIGRATIONS=true is the explicit escape hatch.
set -eu
if [ "${SKIP_MIGRATIONS:-}" != "true" ]; then
  if [ -z "${ALEMBIC_DATABASE_URL:-}" ]; then
    echo "ALEMBIC_DATABASE_URL (app_owner, direct Neon host) is not set; refusing to start on an unmigrated schema." >&2
    exit 1
  fi
  alembic upgrade head
fi
exec uvicorn app.main:app --host 0.0.0.0 --port "$PORT" --workers 1 \
  --proxy-headers --forwarded-allow-ips '*' --no-server-header
