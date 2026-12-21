#!/usr/bin/env bash
# Restore a SanctumSure backup into an EMPTY database, then check it (verify.py).
#   RESTORE_DB=sanctumsure_restore STORAGE_RESTORE_DIR=/srv/restore/storage ./restore.sh /backups/sanctumsure-<stamp>
# The target database must already exist with the citext and pgcrypto extensions and the
# application role (deploy/init-db.sql), so the dumped grants to that role apply. Never point this at the live database.
set -euo pipefail
SRC=${1:?backup directory}
: "${RESTORE_DB:?}"
(cd "$SRC" && grep -v '^alembic_version=' MANIFEST.sha256 | sha256sum --check --quiet)
for f in "$SRC"/*.age; do
  [ -e "$f" ] || continue
  age -d -i "${BACKUP_AGE_IDENTITY:?set BACKUP_AGE_IDENTITY to decrypt}" -o "${f%.age}" "$f"
done
# Extensions are created by deploy/init-db.sql as a superuser, so leave them (and their comments) out.
LIST=$(mktemp)
pg_restore --list "$SRC/db.dump" | grep -v -E ' (EXTENSION|COMMENT - EXTENSION) ' > "$LIST"
pg_restore --no-owner --exit-on-error --use-list "$LIST" --dbname "$RESTORE_DB" "$SRC/db.dump"
rm -f "$LIST"
if [ -f "$SRC/storage.tar" ] && [ -n "${STORAGE_RESTORE_DIR:-}" ]; then
  mkdir -p "$STORAGE_RESTORE_DIR" && tar -C "$STORAGE_RESTORE_DIR" -xf "$SRC/storage.tar"
fi
echo "Restored into $RESTORE_DB"
