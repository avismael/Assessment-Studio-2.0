#!/usr/bin/env bash
# Restore a custom-format dump into an explicitly named target database.
#
#   DATABASE_URL=postgresql+psycopg://user:pass@host:5432/assessment \
#     ./scripts/restore.sh --target-db assessment_restore \
#     --dump backups/assessment-20261129T120000Z.dump
#
# The script refuses to restore over the source database, creates the target
# when it is missing, refuses to touch a pre-existing target unless
# --recreate is passed explicitly, and prints per-table row counts.
set -euo pipefail

target_db=""
dump=""
recreate="no"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --target-db)
      target_db="${2:?--target-db needs a value}"
      shift 2
      ;;
    --dump)
      dump="${2:?--dump needs a value}"
      shift 2
      ;;
    --recreate)
      recreate="yes"
      shift
      ;;
    -h | --help)
      sed -n '2,10p' "$0"
      exit 0
      ;;
    *)
      echo "Unknown argument: $1" >&2
      exit 2
      ;;
  esac
done

if [[ -z "${DATABASE_URL:-}" ]]; then
  echo "DATABASE_URL is required (it names the source database)." >&2
  exit 1
fi
if [[ -z "$target_db" || -z "$dump" ]]; then
  echo "--target-db and --dump are required." >&2
  exit 2
fi
if [[ ! -f "$dump" ]]; then
  echo "Dump file not found: $dump" >&2
  exit 1
fi

case "$DATABASE_URL" in
  postgresql+psycopg://*) pg_url="${DATABASE_URL/postgresql+psycopg:/postgresql:}" ;;
  postgresql://*) pg_url="$DATABASE_URL" ;;
  *)
    echo "DATABASE_URL must use the postgresql+psycopg or postgresql scheme." >&2
    exit 1
    ;;
esac

if [[ "$pg_url" == *"?"* ]]; then
  echo "DATABASE_URL must not carry query parameters." >&2
  exit 1
fi

source_base="${pg_url%/*}"
source_db="${pg_url##*/}"
if [[ "$target_db" == "$source_db" ]]; then
  echo "Refusing to restore over the source database '$source_db'." >&2
  exit 1
fi
if ! [[ "$target_db" =~ ^[a-z][a-z0-9_]{0,62}$ ]]; then
  echo "Target database must match ^[a-z][a-z0-9_]{0,62}\$." >&2
  exit 1
fi

command -v psql >/dev/null 2>&1 || {
  echo "psql is not installed." >&2
  exit 1
}
command -v pg_restore >/dev/null 2>&1 || {
  echo "pg_restore is not installed." >&2
  exit 1
}

target_exists="$(psql "$source_base/postgres" -At --no-password \
  -c "SELECT 1 FROM pg_database WHERE datname = '$target_db'")"

if [[ "$target_exists" == "1" ]]; then
  if [[ "$recreate" != "yes" ]]; then
    echo "Target database '$target_db' already exists; pass --recreate to drop and rebuild it." >&2
    exit 1
  fi
  psql "$source_base/postgres" -q --no-password \
    -c "DROP DATABASE \"$target_db\" WITH (FORCE)"
fi

psql "$source_base/postgres" -q --no-password \
  -c "CREATE DATABASE \"$target_db\""

target_url="$source_base/$target_db"
pg_restore --no-owner --no-privileges --exit-on-error --single-transaction \
  --dbname="$target_url" "$dump"

echo "restored=$target_db"
echo "dump=$dump"
echo "tables:"
psql "$target_url" -At --no-password -F ' ' -c "
  SELECT relname, (xpath('/row/c/text()',
    query_to_xml(format('SELECT count(*) AS c FROM %I.%I', schemaname, relname),
      true, true, '')))[1]::text
  FROM pg_stat_user_tables
  ORDER BY relname"
