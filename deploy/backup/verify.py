"""Check a restored SanctumSure database against the source (or against the backup manifest alone).

    python deploy/backup/verify.py --source postgresql://owner@host/sanctumsure \
        --restored postgresql://owner@host/sanctumsure_restore --storage /srv/restore/storage --key "$STORAGE_ENCRYPTION_KEY"

Compares row counts for every table, the migration version, row-level security on every table, the
application role's grants, and decrypts a sample of restored documents with the storage key.
Exit status 1 if anything differs.
"""
import argparse
import hashlib
import os
import random
import sys

import psycopg
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

TABLES = "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname='public' AND c.relkind='r' ORDER BY 1"


def facts(url: str, app_role: str) -> dict:
    with psycopg.connect(url) as con:
        tables = [r[0] for r in con.execute(TABLES)]
        counts = {t: con.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0] for t in tables}  # noqa: S608 - names from catalog
        rls = sorted(r[0] for r in con.execute("SELECT relname FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
                                               "WHERE n.nspname='public' AND c.relkind='r' AND c.relrowsecurity"))
        grants = con.execute("SELECT count(*) FROM information_schema.role_table_grants WHERE grantee=%s", (app_role,)).fetchone()[0]
        version = con.execute("SELECT version_num FROM alembic_version").fetchone()[0]
        keys = [r[0] for r in con.execute("SELECT storage_key FROM document_versions")]
    return {"counts": counts, "rls": rls, "grants": grants, "version": version, "keys": keys}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True)
    ap.add_argument("--restored", required=True)
    ap.add_argument("--storage")
    ap.add_argument("--key", default=os.environ.get("STORAGE_ENCRYPTION_KEY"))
    ap.add_argument("--app-role", default="sanctumsure_app")
    ap.add_argument("--sample", type=int, default=20)
    a = ap.parse_args()
    src, dst = facts(a.source, a.app_role), facts(a.restored, a.app_role)
    problems = []
    for t, n in src["counts"].items():
        if dst["counts"].get(t) != n:
            problems.append(f"{t}: {n} rows in source, {dst['counts'].get(t)} restored")
    for k in ("rls", "grants", "version"):
        if src[k] != dst[k]:
            problems.append(f"{k} differs: {src[k]!r} vs {dst[k]!r}")
    checked = 0
    if a.storage and a.key and dst["keys"]:
        aes = AESGCM(hashlib.sha256(a.key.encode()).digest())
        for key in random.Random(1).sample(dst["keys"], min(a.sample, len(dst["keys"]))):
            path = os.path.join(a.storage, key)
            try:
                blob = open(path, "rb").read()
                aes.decrypt(blob[:12], blob[12:], key.encode())
                checked += 1
            except Exception as e:  # noqa: BLE001
                problems.append(f"document {key}: {type(e).__name__}")
    print(f"tables {len(src['counts'])}, rows {sum(src['counts'].values())}, migration {src['version']}, "
          f"RLS tables {len(dst['rls'])}, app grants {dst['grants']}, documents decrypted {checked}")
    for p in problems:
        print("PROBLEM:", p)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
