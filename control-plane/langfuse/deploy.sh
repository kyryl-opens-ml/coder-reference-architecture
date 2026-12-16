#!/bin/bash
# The trace store in the control plane: Langfuse v3 on Railway, six services.
#
#   langfuse-web         the UI and the API the gateway traces to (the only public one)
#   langfuse-worker      ingests events into ClickHouse
#   langfuse-db          Postgres: users, projects, API keys
#   langfuse-clickhouse  the traces themselves
#   Redis                the ingestion queue
#   langfuse-minio       S3-compatible blob store for raw events (minio/Dockerfile)
#
# Then it points the gateway at it and redeploys the gateway.
#
# Safe to run again: a service that exists is left as it is. Every value below
# is a secret you generate once and keep (docs/deploy.md has the one-liners):
#
#   RAILWAY_TOKEN                 a project token
#   LANGFUSE_DB_PASSWORD  LANGFUSE_CLICKHOUSE_PASSWORD  LANGFUSE_MINIO_PASSWORD
#   LANGFUSE_NEXTAUTH_SECRET  LANGFUSE_SALT  LANGFUSE_ENCRYPTION_KEY (64 hex characters)
#   LANGFUSE_PUBLIC_KEY (pk-lf-…)  LANGFUSE_SECRET_KEY (sk-lf-…)   the project's API keys
#   LANGFUSE_USER_EMAIL  LANGFUSE_USER_PASSWORD                    the first user's login
#
# Why the helper: with a project token the CLI cannot attach a volume, and it
# does not start a service it created from an image (railway_api.py does both).
# shellcheck disable=SC2016  # ${{service.VARIABLE}} is for Railway to resolve, not this shell
set -eu
HERE="$(cd "$(dirname "$0")" && pwd)"
API="python3 $HERE/../../scripts/railway_api.py"
missing() { [ "$($API status "$1")" = "missing" ]; }

# --- stores -------------------------------------------------------------------
if missing langfuse-db; then
  railway add --service langfuse-db --image ghcr.io/railwayapp-templates/postgres-ssl:17 \
    --variables "POSTGRES_USER=postgres" --variables "POSTGRES_PASSWORD=$LANGFUSE_DB_PASSWORD" \
    --variables "POSTGRES_DB=langfuse" --variables "PGDATA=/var/lib/postgresql/data/pgdata" > /dev/null 2>&1 || true
  $API volume langfuse-db /var/lib/postgresql/data
  sleep 8   # Railway refuses volumes created back to back
fi
if missing langfuse-clickhouse; then
  railway add --service langfuse-clickhouse --image clickhouse/clickhouse-server:24.12 \
    --variables "CLICKHOUSE_DB=default" --variables "CLICKHOUSE_USER=clickhouse" \
    --variables "CLICKHOUSE_PASSWORD=$LANGFUSE_CLICKHOUSE_PASSWORD" \
    --variables "CLICKHOUSE_DEFAULT_ACCESS_MANAGEMENT=1" > /dev/null 2>&1 || true
  $API volume langfuse-clickhouse /var/lib/clickhouse
  sleep 8
fi
missing Redis && { railway add --database redis > /dev/null 2>&1 || true; }
if missing langfuse-minio; then
  railway add --service langfuse-minio --variables "MINIO_ROOT_USER=minio" \
    --variables "MINIO_ROOT_PASSWORD=$LANGFUSE_MINIO_PASSWORD" > /dev/null 2>&1 || true
  $API volume langfuse-minio /data
  railway up "$HERE/minio" --path-as-root --service langfuse-minio --detach
fi

# --- Langfuse -----------------------------------------------------------------
# Everything reaches everything else over Railway's private network; the
# ${{service.VARIABLE}} references are resolved by Railway, not by this shell.
COMMON=(
  --variables 'DATABASE_URL=postgresql://postgres:${{langfuse-db.POSTGRES_PASSWORD}}@${{langfuse-db.RAILWAY_PRIVATE_DOMAIN}}:5432/langfuse'
  --variables "SALT=$LANGFUSE_SALT"
  --variables "ENCRYPTION_KEY=$LANGFUSE_ENCRYPTION_KEY"
  --variables 'CLICKHOUSE_URL=http://${{langfuse-clickhouse.RAILWAY_PRIVATE_DOMAIN}}:8123'
  --variables 'CLICKHOUSE_MIGRATION_URL=clickhouse://${{langfuse-clickhouse.RAILWAY_PRIVATE_DOMAIN}}:9000'
  --variables 'CLICKHOUSE_USER=clickhouse'
  --variables 'CLICKHOUSE_PASSWORD=${{langfuse-clickhouse.CLICKHOUSE_PASSWORD}}'
  --variables 'CLICKHOUSE_CLUSTER_ENABLED=false'
  --variables 'REDIS_HOST=${{Redis.REDISHOST}}'
  --variables 'REDIS_PORT=${{Redis.REDISPORT}}'
  --variables 'REDIS_AUTH=${{Redis.REDIS_PASSWORD}}'
  --variables 'LANGFUSE_S3_EVENT_UPLOAD_BUCKET=langfuse'
  --variables 'LANGFUSE_S3_EVENT_UPLOAD_PREFIX=events/'
  --variables 'LANGFUSE_S3_EVENT_UPLOAD_REGION=auto'
  --variables 'LANGFUSE_S3_EVENT_UPLOAD_ENDPOINT=http://${{langfuse-minio.RAILWAY_PRIVATE_DOMAIN}}:9000'
  --variables 'LANGFUSE_S3_EVENT_UPLOAD_ACCESS_KEY_ID=minio'
  --variables 'LANGFUSE_S3_EVENT_UPLOAD_SECRET_ACCESS_KEY=${{langfuse-minio.MINIO_ROOT_PASSWORD}}'
  --variables 'LANGFUSE_S3_EVENT_UPLOAD_FORCE_PATH_STYLE=true'
  --variables 'LANGFUSE_S3_MEDIA_UPLOAD_BUCKET=langfuse'
  --variables 'LANGFUSE_S3_MEDIA_UPLOAD_PREFIX=media/'
  --variables 'LANGFUSE_S3_MEDIA_UPLOAD_REGION=auto'
  --variables 'LANGFUSE_S3_MEDIA_UPLOAD_ENDPOINT=http://${{langfuse-minio.RAILWAY_PRIVATE_DOMAIN}}:9000'
  --variables 'LANGFUSE_S3_MEDIA_UPLOAD_ACCESS_KEY_ID=minio'
  --variables 'LANGFUSE_S3_MEDIA_UPLOAD_SECRET_ACCESS_KEY=${{langfuse-minio.MINIO_ROOT_PASSWORD}}'
  --variables 'LANGFUSE_S3_MEDIA_UPLOAD_FORCE_PATH_STYLE=true'
  --variables 'LANGFUSE_S3_BATCH_EXPORT_ENABLED=false'
  --variables 'TELEMETRY_ENABLED=false'
)
if missing langfuse-web; then
  # One organisation, one project, one user and one pair of API keys, created
  # on first start. Sign-up is closed: the URL is public.
  railway add --service langfuse-web --image langfuse/langfuse:3 "${COMMON[@]}" \
    --variables 'PORT=3000' --variables 'HOSTNAME=0.0.0.0' \
    --variables 'NEXTAUTH_URL=https://${{RAILWAY_PUBLIC_DOMAIN}}' \
    --variables "NEXTAUTH_SECRET=$LANGFUSE_NEXTAUTH_SECRET" \
    --variables 'AUTH_DISABLE_SIGNUP=true' \
    --variables 'LANGFUSE_INIT_ORG_ID=coder-demo' \
    --variables 'LANGFUSE_INIT_ORG_NAME=Coder reference architecture demo' \
    --variables 'LANGFUSE_INIT_PROJECT_ID=coder-workspaces' \
    --variables 'LANGFUSE_INIT_PROJECT_NAME=coder-workspaces' \
    --variables "LANGFUSE_INIT_PROJECT_PUBLIC_KEY=$LANGFUSE_PUBLIC_KEY" \
    --variables "LANGFUSE_INIT_PROJECT_SECRET_KEY=$LANGFUSE_SECRET_KEY" \
    --variables "LANGFUSE_INIT_USER_EMAIL=$LANGFUSE_USER_EMAIL" \
    --variables 'LANGFUSE_INIT_USER_NAME=Admin' \
    --variables "LANGFUSE_INIT_USER_PASSWORD=$LANGFUSE_USER_PASSWORD" > /dev/null 2>&1 || true
  railway domain --service langfuse-web --port 3000
  $API deploy langfuse-web
fi
if missing langfuse-worker; then
  railway add --service langfuse-worker --image langfuse/langfuse-worker:3 "${COMMON[@]}" \
    --variables 'NEXTAUTH_URL=https://${{langfuse-web.RAILWAY_PUBLIC_DOMAIN}}' > /dev/null 2>&1 || true
  $API deploy langfuse-worker
fi

# --- the gateway traces to it -------------------------------------------------
railway variables --service gateway --skip-deploys \
  --set "LANGFUSE_PUBLIC_KEY=$LANGFUSE_PUBLIC_KEY" \
  --set "LANGFUSE_SECRET_KEY=$LANGFUSE_SECRET_KEY" \
  --set 'LANGFUSE_HOST=http://${{langfuse-web.RAILWAY_PRIVATE_DOMAIN}}:3000' > /dev/null
railway up "$HERE/../gateway" --path-as-root --service gateway --detach

$API services
