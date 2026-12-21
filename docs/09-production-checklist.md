# Production deployment checklist

Tick every item before real churches' data goes in. Each item has an owner: **Eng** (engineering), **Ops** (hosting), **Biz** (business decisions), **DPO** (data protection adviser) or **Reg** (regulatory administrators). Items marked ✅ were completed and tested in the build. Everything else needs doing in the real environment.

## Application (built and tested)

- ✅ Tenant isolation:
  - row-level security on every table, and the app role can't bypass it (security sweep test);
  - every organisation-scoped route is checked against another church.
- ✅ Refresh tokens in an httpOnly, SameSite=Strict cookie. Sign-out revokes the session.
- ✅ MFA secrets encrypted in the database. MFA enforced for administrator roles (production won't start without it).
- ✅ Shared rate limits through Redis (production won't start without `REDIS_URL`).
- ✅ Production refuses default secrets and the development virus scanner.
- ✅ Security headers (CSP, nosniff, frame deny, HSTS in production), gzip, and API docs switched off in production.
- ✅ Dependency audits clean and enforced in CI.
- ✅ Automated accessibility check: 0 WCAG 2.2 AA violations on 18 pages.
- ✅ Large-denomination performance: 10,000 churches in about 4 s.
- ✅ Backup, restore and verify scripts, with a successful drill.

## Hosting and security (Ops / Eng)

- [ ] UK-region hosting chosen, with a data processing agreement signed (DPO).
- [ ] Managed PostgreSQL 16:
  - [ ] encryption at rest;
  - [ ] point-in-time recovery of at least 14 days;
  - [ ] a standby for failover;
  - [ ] not reachable from the internet.
- [ ] Roles created from `deploy/init-db.sql` with new passwords; `alembic upgrade head` run as the owner.
- [ ] S3 bucket:
  - [ ] UK region;
  - [ ] SSE-KMS;
  - [ ] versioning;
  - [ ] public access blocked;
  - [ ] lifecycle rule for old versions;
  - [ ] replication to a second UK region.
- [ ] Redis 7 (private network).
- [ ] ClamAV on the workers, with `freshclam` running; alert if signatures are older than 48 hours.
- [ ] Secrets in a secrets manager:
  - [ ] `JWT_SECRET`, `STORAGE_ENCRYPTION_KEY`, `FIELD_ENCRYPTION_KEY` (64 random characters each);
  - [ ] database passwords, Stripe keys, AI key;
  - [ ] age identity for backups.
- [ ] TLS everywhere; HSTS preload considered; `CORS_ORIGINS` and `APP_BASE_URL` set to the real domain.
- [ ] Web application firewall / DDoS protection in front of the load balancer.
- [ ] At least 2 API instances and at least 1 worker; health checks on `/api/health`.
- [ ] Central logging (90 days, restricted access), metrics and the alerts listed in `docs/06-deployment-and-operations.md` section 7.
- [ ] Daily `backup.sh` with `BACKUP_AGE_RECIPIENT` set; retention of 35 daily and 12 monthly backups.
- [ ] **Restore drill repeated on production-sized data, with the time recorded** (this is the measured recovery time).
- [ ] Container images scanned; base images patched monthly.
- [ ] **Independent penetration test of staging; findings fixed or accepted in writing.**

## Data protection (DPO / Biz)

- [ ] Data protection pack (`docs/08-data-protection.md`) completed. Every *to confirm* item decided, especially:
  - [ ] the Article 9 conditions for disclosures to the Commission and to denominations;
  - [ ] the Article 10 condition for trustee declarations.
- [ ] DPIA completed and signed off.
- [ ] Customer terms with Article 28 processor clauses; subprocessor list published.
- [ ] Privacy notice on the website and at sign-up.
- [ ] Anthropic (if AI is switched on):
  - [ ] data processing agreement and transfer mechanism confirmed;
  - [ ] no-training terms confirmed;
  - [ ] otherwise leave `LLM_PROVIDER=none`.
- [ ] Email provider chosen and connected (until then, invitations and reminders stay in the outbox).
- [ ] Subject access, erasure and end-of-contract deletion procedures written for the support team (see section 5 of the pack).
- [ ] Breach response contacts and ICO reporting route agreed.

## Regulatory content (Reg)

- [ ] Two regulatory administrators set up, both with MFA.
- [ ] Every seeded rule set reviewed against its source and re-approved by two different people (`docs/03-regulatory-rules.md`).
- [ ] Every knowledge entry read against its source and confirmed.
- [ ] Open legal points in `docs/03-regulatory-rules.md` confirmed by a charity law professional.
- [ ] `www.gov.uk` reachable from the worker; `REGULATORY_MONITOR_ENABLED=true`.

## Commercial (Biz)

- [ ] Plan prices, limits and trial length set on Platform administration → Plans (the seeded values are placeholders).
- [ ] VAT position decided; Stripe Tax configured if needed.
- [ ] Stripe:
  - [ ] products and prices created;
  - [ ] price ids pasted into the Plans tab;
  - [ ] webhook set up;
  - [ ] full cycle tested in test mode (trial, checkout, renewal, failed payment, cancellation);
  - [ ] then live keys added.
- [ ] Terms of service and acceptable use; a support email address and response times.

## Accessibility and acceptance (Biz / Eng)

- [ ] Manual accessibility test:
  - [ ] NVDA and VoiceOver on the main journeys;
  - [ ] keyboard-only use;
  - [ ] 400% zoom;
  - [ ] colour contrast of any brand changes.
- [ ] User acceptance testing with at least:
  - [ ] one small independent church;
  - [ ] one church in a qualifying denomination;
  - [ ] one denomination administrator;
  - [ ] one adviser.

  Use the journey in spec section 24 as the script.
- [ ] Load test on staging, at the expected peak plus 50%.

## Go-live

- [ ] `ENVIRONMENT=production`; no `--demo` seed; demo accounts absent.
- [ ] First platform super administrator created and MFA turned on.
- [ ] Smoke test: sign up a test church, upload a document, open the denomination dashboard, run an eligibility check; then delete the test church.
- [ ] On-call rota and escalation contacts.
