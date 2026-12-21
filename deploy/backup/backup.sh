#!/usr/bin/env bash
# SanctumSure backup: database (custom format) + document store, then a manifest with checksums.
# Documents are already encrypted at rest by the application; the database dump is encrypted here
# with age when BACKUP_AGE_RECIPIENT is set (required in production: dumps hold personal data).
#
#   PGHOST=... PGUSER=sanctumsure_owner PGPASSWORD=... PGDATABASE=sanctumsure \
#   STORAGE_DIR=/srv/sanctumsure/storage BACKUP_DIR=/backups ./backup.sh
#
# With S3 storage, rely on bucket versioning plus cross-region replication instead of copying files
# (see docs/08-operations.md); set STORAGE_DIR="" to skip the file copy.
set -euo pipefail
: "${PGDATABASE:?}" "${BACKUP_DIR:?}"
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
OUT="$BACKUP_DIR/sanctumsure-$STAMP"
mkdir -p "$OUT"
pg_dump --format=custom --no-owner --file "$OUT/db.dump" "$PGDATABASE"
if [ -n "${STORAGE_DIR:-}" ]; then
  tar -C "$STORAGE_DIR" -cf "$OUT/storage.tar" .
fi
if [ -n "${BACKUP_AGE_RECIPIENT:-}" ]; then
  for f in "$OUT"/db.dump "$OUT"/storage.tar; do
    [ -f "$f" ] && age -r "$BACKUP_AGE_RECIPIENT" -o "$f.age" "$f" && rm "$f"
  done
elif [ "${ENVIRONMENT:-development}" = "production" ]; then
  echo "BACKUP_AGE_RECIPIENT must be set in production" >&2; exit 1
fi
(cd "$OUT" && sha256sum ./* > MANIFEST.sha256)
psql -Atc "SELECT 'alembic_version=' || version_num FROM alembic_version" "$PGDATABASE" >> "$OUT/MANIFEST.sha256"
echo "$OUT"
