#!/usr/bin/env bash
# Dump the operational database in pg_dump custom format.
#
#   DATABASE_URL=postgresql+psycopg://user:pass@host:5432/assessment \
#     ./scripts/backup.sh [--output-dir DIR]
#
# The file is timestamped, checksummed and printed. It is not encrypted: the
# operator encrypts it at rest (age, gpg or an encrypted volume) before it
# leaves the host. The SQLAlchemy driver suffix is dropped for libpq.
set -euo pipefail

output_dir="backups"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --output-dir)
      output_dir="${2:?--output-dir needs a value}"
      shift 2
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
  echo "DATABASE_URL is required and must point at the database to dump." >&2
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

command -v pg_dump >/dev/null 2>&1 || {
  echo "pg_dump is not installed." >&2
  exit 1
}

umask 077
mkdir -p "$output_dir"
stamp="$(date -u +%Y%m%dT%H%M%SZ)"
destination="$output_dir/assessment-$stamp.dump"

pg_dump --format=custom --no-password --file="$destination" --dbname="$pg_url"
digest="$(sha256sum "$destination" | cut -d' ' -f1)"
size="$(wc -c <"$destination" | tr -d ' ')"

echo "backup=$destination"
echo "bytes=$size"
echo "sha256=$digest"
