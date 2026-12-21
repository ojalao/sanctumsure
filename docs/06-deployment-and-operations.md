# Deployment and operations

This covers how to run SanctumSure in production, how to back it up and restore it, and what to do when something goes wrong. The [production checklist](09-production-checklist.md) is the sign-off list. This page explains each item.

## 1. What runs where

| Component | What it is | Production notes |
|---|---|---|
| Web | Next.js app (`frontend/`, `npm run build && npm start`) | Serves pages and proxies `/api/*` to the API. Put it behind a TLS-terminating load balancer. |
| API | FastAPI (`uvicorn app.main:app --workers N`) | Stateless; run 2 or more instances. Each needs the same secrets. |
| Worker | `python -m app.worker` | Document processing (with `PROCESS_INLINE=false`), reminders, regulatory monitoring. Needs ClamAV and Tesseract. LibreOffice is optional, for legacy Office files. |
| PostgreSQL 16 | Primary data store | Managed service in a UK region, encryption at rest, point-in-time recovery switched on. |
| Redis 7 | Shared rate limits | Required in production (`REDIS_URL`). Holds no personal data. |
| Object storage | S3-compatible bucket (`STORAGE_BACKEND=s3`) | UK region, SSE-KMS, versioning, block public access, lifecycle rule for old versions. |
| ClamAV | `clamd` reachable from the worker | Production refuses to start with the built-in scanner. Keep signatures updated (`freshclam`). |

Optional services: an email provider (the outbox table holds messages until one is connected), Stripe (card payments), and Anthropic (AI reading and answers, off by default).

## 2. First deployment

1. Create the database roles: run `deploy/init-db.sql` as a superuser, changing both passwords. `sanctumsure_app` must not own tables and must not have BYPASSRLS. The security sweep test checks this.
2. Set the environment from `backend/.env.example`. Production refuses to start unless every one of these is set:
   - `JWT_SECRET`, `STORAGE_ENCRYPTION_KEY`, `FIELD_ENCRYPTION_KEY`: 64 random characters each, from the secrets manager.
   - `REQUIRE_MFA_FOR_ADMINS=true`
   - `REDIS_URL`
   - `SCANNER=clamav` and `CLAMD_SOCKET`
3. Run migrations as the owner role: `DATABASE_URL=$DATABASE_OWNER_URL alembic upgrade head`.
4. Seed the platform root and the approved rule sets: `python -m app.seed.seed`. **Do not add `--demo` in production.**
5. Create the first platform super administrator, either with the helper in `app/seed/seed.py` or by SQL as the owner. Sign in and turn on two-step verification; the platform asks for it before anything else.
6. Two regulatory administrators review and re-approve every seeded rule set and knowledge entry (see `docs/03-regulatory-rules.md`).
7. Set plan prices on Platform administration → Plans, and switch on Stripe if card payments are wanted (README, "Billing").

**Keys never go in the frontend.** The browser only ever sees the access token for the signed-in person.

## 3. Upgrades

1. Take a backup (section 4).
2. Deploy the new API and worker images.
3. Run `alembic upgrade head` as the owner role before switching traffic. Migrations are written to be additive, so the old version keeps working during a rolling deploy.
4. Run the smoke check: sign in, open a church dashboard, upload a test document to a demo church, and open the denomination dashboard.

Every migration has a tested downgrade, but restoring a backup is the safer way to roll back a release that changed data.

## 4. Backups

Two layers:

- **Continuous.** The managed database's point-in-time recovery (keep at least 14 days), and S3 versioning with cross-region replication inside the UK.
- **Daily logical backups.** Run `deploy/backup/backup.sh`. It produces:
  - a `pg_dump` in custom format, keeping grants so the application role's access comes back;
  - a tar of the document store (for local storage);
  - a SHA-256 manifest that also records the migration version.

  In production, set `BACKUP_AGE_RECIPIENT` and the dump is encrypted with [age](https://age-encryption.org); the script refuses to run without it. Documents are already encrypted by the application. Keep the decryption identity in the secrets manager, separate from the backups.

Suggested retention: daily for 35 days, monthly for 12 months, then delete, matching the retention set out in the [data protection pack](08-data-protection.md).

## 5. Restore drill (tested 21 December 2026)

Restore into an **empty** database, never the live one:

```bash
createdb -O sanctumsure_owner sanctumsure_restore
psql -d sanctumsure_restore -c "CREATE EXTENSION citext; CREATE EXTENSION pgcrypto;"
RESTORE_DB=sanctumsure_restore STORAGE_RESTORE_DIR=/srv/restore/storage deploy/backup/restore.sh /backups/sanctumsure-<stamp>
python deploy/backup/verify.py --source <live owner URL> --restored <restore owner URL> \
    --storage /srv/restore/storage --key "$STORAGE_ENCRYPTION_KEY"
```

`restore.sh` checks the manifest before restoring. `verify.py` checks the restored copy against the source:

- row counts for every table;
- the migration version;
- row-level security on every table;
- the application role's grants;
- that a sample of documents decrypts with the storage key.

The drill was run on the development database, after adding 10,000 load-test churches and six uploaded sample documents:

| Step | Result |
|---|---|
| Backup | 0.4 s, 4.0 MB (51 tables, 55,343 rows, 6 encrypted documents) |
| Restore | 0.8 s |
| Verify | All row counts equal, migration 0009, RLS on all 50 application tables, 151 grants to the application role, 6 of 6 documents decrypted. Exit status 0 |
| App on the restored copy | The API was started against `sanctumsure_restore`. The church administrator signed in and saw the dashboard and all 6 documents. Another church's administrator got 404 on the same church, so isolation survived the restore |

Production restores will take longer at real volume. Repeat the drill every quarter and after any change to the schema or storage, and record the time taken. That time is your measured recovery time.

## 6. Disaster recovery

| Scenario | Target | What to do |
|---|---|---|
| API or web instance fails | No data loss; minutes | The load balancer drops it; the orchestrator replaces it. The instances hold no state. |
| Redis lost | No data loss | Rate limits fail open (logged); database lockouts still protect accounts. Replace Redis. |
| Database primary fails | RPO under 5 minutes, RTO under 1 hour | Managed failover to the standby. If unavailable, point-in-time restore to a new instance, then update `DATABASE_URL`. |
| Data corrupted or deleted by mistake | RPO up to 5 minutes (PITR) or 24 hours (daily dump) | Restore to a new database, run `verify.py`, copy back only the affected rows, or switch over if the damage is wide. Record it in the audit log and the incident log. |
| Region lost | RTO under 1 day | Restore the latest replicated dump and replicated bucket in the secondary UK region; redeploy from the container registry. |
| Secret leaked | Hours | Rotate it:<br>• `JWT_SECRET` signs everyone out.<br>• `FIELD_ENCRYPTION_KEY` needs MFA secrets re-encrypting; write a migration like 0009 that decrypts with the old key and encrypts with the new one.<br>• `STORAGE_ENCRYPTION_KEY` needs documents re-encrypting; with S3, rotate the KMS key instead.<br>• Stripe keys are rotated in Stripe. |

**These targets are proposals.** The business needs to agree them and confirm that the hosting provider can meet them.

## 7. Monitoring and logging

- **Uptime.** Check `GET /api/health` every minute from outside the hosting provider.
- **Metrics.** Track:
  - request rate, latency (p50/p95) and 5xx rate for each API instance;
  - worker queue depth and documents stuck in "processing";
  - database connections, replication lag and storage;
  - Redis availability;
  - ClamAV signature age.
- **Logs.** The API and worker write structured logs to stdout. Ship them to a central store with 90-day retention, and restrict access to it. The logs never contain document text, questions put to the assistant, or AI answers.
- **Alerts.** Alert on each of these:
  - 5xx rate above 1% for 5 minutes;
  - p95 latency above 2 s for 10 minutes;
  - repeated sign-in failures across many accounts;
  - webhook signature failures;
  - backup job failure;
  - ClamAV signatures older than 48 hours.
- **Audit log.** Lives in the database (`audit_logs`, append-only). It is part of every backup.

## 8. Security incidents and personal data breaches

1. **Contain.** Revoke the affected sessions. Setting `revoked_at` on that user's `refresh_tokens` signs them out everywhere. Rotate secrets if they may have leaked, and suspend accounts if needed.
2. **Assess.** Use the audit log and login history to see whose data was involved.
3. **Report.** A personal data breach that risks people's rights must be reported to the ICO within 72 hours of becoming aware of it. Under SanctumSure's processor terms, tell the affected church or denomination (the controller) without undue delay, because they decide on reporting to the ICO and to the Charity Commission (a serious incident report).
4. **Record.** Log every breach, whether reported or not, with the facts, effects and remedial action.

Further detail is in the [data protection pack](08-data-protection.md).
