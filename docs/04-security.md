# Security and data protection

## Controls implemented

- **Tenant isolation in the database.** RLS policies on all tenant tables call `app_can_access_org()` /
  `app_can_access_path()` (SECURITY DEFINER, pinned `search_path`). The API connects as
  `sanctumsure_app`, which does not own the tables and has no BYPASSRLS. Without a user context the
  role sees nothing. Tests prove cross-tenant reads and writes fail even with raw SQL.
- **No tenant enumeration.** Inaccessible organisations return 404, not 403.
- **Passwords:** Argon2id, 12+ characters, deny-list, timing-equalised unknown-user path.
- **Sessions:** 15-minute JWT access tokens held in memory; rotating refresh tokens stored hashed and sent only as an httpOnly, SameSite=Strict cookie on `/api/auth` (never readable by page scripts); reuse revokes the family; sign-out and password reset revoke sessions.
- **MFA:** TOTP; secrets encrypted in the database (AES-256-GCM, `FIELD_ENCRYPTION_KEY`); separate short-lived challenge token type; required for administrator roles (`MFA_REQUIRED_ROLES`) and remembered across session refreshes.
- **Abuse:** rate limits on login, sign-up, MFA, reset and the assistant, shared across API instances through Redis; account lockout after 5 failures; login history (append-only).
- **Least privilege:** per-organisation roles; grant limits prevent escalation; adviser access can expire;
  support staff have no tenant access by default.
- **Audit:** append-only (UPDATE/DELETE revoked); DOB, address, secrets redacted from audit payloads.
- **Personal data minimisation:** trustee DOB and home address hidden from roles without `trustees.view_private`.
- **Headers:** CSP `default-src 'none'` on API responses, nosniff, frame deny, referrer policy, no-store; HSTS in production; API docs disabled in production.
- **Secrets:** environment variables from a secrets manager; production refuses default JWT, storage and field keys, the development scanner, missing Redis and disabled admin MFA; nothing sensitive in the frontend.
- **Continuous checks:** `test_security_sweep.py` fails the build if any table lacks row-level security, if the app role could bypass it, or if any organisation-scoped GET route answers another church; `pip-audit` and `npm audit` fail CI on known-vulnerable dependencies.
- **Backups:** encrypted (age) daily dumps plus point-in-time recovery; restore drill and verification script in `deploy/backup/`.

### Documents (Phase 2)

- **Intake:** extension allowlist checked against the sniffed content type; 25 MB per file; ZIPs expanded one
  level only, with limits on entries, total size and compression ratio, and no encrypted or nested archives.
- **Scanning:** every file (including each file inside a ZIP) is scanned before it is stored or read.
  Production refuses to start unless `SCANNER=clamav`. Files with macros, PDF scripts, launch actions or
  embedded files are refused. Blocked uploads are audited and never stored.
- **Storage:** originals are encrypted at rest (AES-256-GCM locally, SSE-KMS on S3) under per-organisation
  key prefixes. Production refuses the default storage key.
- **Access:** downloads use HMAC-signed links that expire after 5 minutes and are bound to one user; the
  link is re-checked against RLS and role on use. Downloads are served as attachments with a sandboxing CSP;
  PDFs are previewed as server-rendered page images so document scripts never run in the browser.
- **Confidentiality levels:** internal, confidential and restricted, mapped to role permissions. Personal
  values extracted from documents (attendees, trustees, safeguarding lead) are hidden from users who
  cannot review documents.
- **Parsing:** documents are parsed, never executed. Legacy Office files are converted by LibreOffice in a
  throwaway profile and directory with a timeout.

### AI processing

- Off by default. It needs both a platform-level provider (`LLM_PROVIDER=anthropic`) and a church
  administrator's opt-in for that church; the change is audited.
- Only text with bank details, NI numbers, email addresses, phone numbers, dates of birth and postcodes
  removed is sent. The provider is used through its API under commercial terms that do not train on
  customer content; confirm the data-processing addendum and UK/EU transfer terms before enabling it.
- Every call is recorded in `ai_processing_logs` (provider, model, characters sent, redaction counts,
  outcome; no content). The log is append-only for the app role.
- The AI must quote its source for every value; quotes not found in the document are flagged and
  marked low confidence. Nothing the AI finds changes church records until a person confirms it.
- Providers sit behind an interface (`app/documents/ai.py`), so another vendor can be added without
  changing the pipeline.

### Registration and trustees (Phase 3)

- Five new tenant tables with row-level security; declarations and approvals are insert-only for the app role (no UPDATE or DELETE grants), so history cannot be rewritten.
- A trustee can confirm details and make declarations only for their own linked trustee record; administrators cannot declare on a trustee's behalf.
- Declaration answers (which can include criminal-offence data under UK GDPR Article 10) are shown only to people with permission to view private trustee data, and only when a declaration needs review. The audit log stores the outcome, never the answers.
- Trustee approvals are bound to the application version and a SHA-256 hash of the answers; any change invalidates them.
- The application pack contains private trustee data, so it needs that permission, is served with `Cache-Control: no-store`, and every download is audited.
- Bank account numbers are not collected.
- Every request commits its transaction before the response is sent (`Depends(get_db, scope="function")`, enforced by a test), so a client is never told a change succeeded when it was not saved.

### Denominational portal (Phase 4)

- Three new tenant tables (`import_batches`, `support_assignments`, `org_messages`) with row-level security; a regional administrator only reaches their own region.
- Uploaded registers: CSV or XLSX only, 5 MB and 5,000 rows maximum, parsed in memory (workbooks opened read-only, formulas not evaluated). The raw rows are deleted once the import is committed or cancelled.
- AI column matching sends only the column headings, never cell values (contact names and emails stay in SanctumSure), and is logged.
- Cross-tenant duplicate check uses a security-definer function that answers only "is this charity number already on the platform?"; it never reveals which church.
- Exports contain no trustee personal data, neutralise spreadsheet formula injection (`=`, `+`, `-`, `@` prefixes), are served `no-store`, and are audited.

### Billing and support (Phase 7)

- Card details never reach SanctumSure: Stripe Checkout and the Stripe customer portal collect them. SanctumSure keeps Stripe customer and subscription ids, invoice totals and links.
- Webhooks are accepted only with a valid Stripe signature (`STRIPE_WEBHOOK_SECRET`); each event id is stored first so a replayed event is ignored. The endpoint returns 404 when Stripe is not configured.
- Subscriptions and invoices can be read by the organisation that holds them (row-level security) and changed only by the server or a platform super administrator. A church covered by its denomination sees the plan name only, never the denomination's invoices.
- Manual subscription changes need a written reason and are audited.
- Support requests are tenant data: a church sees only its own; support staff see requests (not church records). Internal notes are hidden from customers by a database policy, not just the screen. Customers are asked not to put trustee personal details or safeguarding information in requests.
- The platform overview returns totals only, computed in a trusted session after the permission check.

## Before production

See `docs/09-production-checklist.md`. Application-side items (cookie sessions, Redis rate limits, encrypted MFA secrets, enforced admin MFA, backup tooling, dependency gates) are done. Still needed in the real environment: WAF, ClamAV signature updates on every worker, S3 bucket policy and versioning, container scanning, an independent penetration test, and the data protection sign-off in `docs/08-data-protection.md`.

## Data protection notes

Religious affiliation is special category data (UK GDPR Art. 9). A per-purpose register of lawful
basis and Article 9 condition is required; Art. 9(2)(d) (not-for-profit bodies) covers processing by
the church about members and regular contacts only, and not disclosure outside the body without
consent, so it cannot be relied on by SanctumSure as a processor's basis for everything. A draft
Record of Processing Activities and DPIA are Phase 8 deliverables and need sign-off by the business's
data protection adviser.
