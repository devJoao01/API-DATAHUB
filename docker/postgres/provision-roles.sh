#!/usr/bin/env bash
set -euo pipefail

mode=${1:-}
case "$mode" in
  provision) sql_file="$(dirname "$0")/provision-roles.sql" ;;
  grants) sql_file="$(dirname "$0")/grant-application-access.sql" ;;
  *)
    printf 'Usage: %s {provision|grants}\n' "$0" >&2
    exit 2
    ;;
esac

required=(POSTGRES_DB POSTGRES_USER POSTGRES_PASSWORD)
if [[ "$mode" == provision ]]; then
  required+=(DB_API_PASSWORD DB_MIGRATIONS_PASSWORD DB_COLLECTOR_PASSWORD DB_BI_PASSWORD)
fi
for name in "${required[@]}"; do
  if [[ -z "${!name:-}" ]]; then
    printf 'Required environment variable is missing: %s\n' "$name" >&2
    exit 2
  fi
done

export PGPASSWORD="$POSTGRES_PASSWORD"
exec psql \
  --no-psqlrc \
  --quiet \
  --set ON_ERROR_STOP=1 \
  --host "${DB_HOST:-postgres}" \
  --port "${DB_PORT:-5432}" \
  --username "$POSTGRES_USER" \
  --dbname "$POSTGRES_DB" \
  --file "$sql_file"
