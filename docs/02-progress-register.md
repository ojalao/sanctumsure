# Development progress register

Last updated: 21 December 2026

## Completed

| Feature | Notes | Tests |
|---|---|---|
| Configurable product name | `PRODUCT_NAME` / `NEXT_PUBLIC_PRODUCT_NAME`; renamed ChurchReg AI → SanctumSure | — |
| Database schema + migrations | Alembic 0001 (tables), 0002 (RLS, path trigger, grants); downgrade tested | migration round-trip |
| Database-level tenant isolation | PostgreSQL RLS on every tenant table; app role is not owner and has no BYPASSRLS; `app.user_id` bound per transaction | `test_tenant_isolation.py` (8 tests incl. raw SQL reads and writes across tenants) |
| Organisation hierarchy | Platform → Denomination → Region → District → Church; independent churches under platform; adviser practices; materialised path | hierarchy test |
| Authentication | Argon2id, password policy, lockout, rate limiting, login history, refresh-token rotation with reuse detection, password reset | `test_auth.py` (12) |
| MFA | TOTP enrol / verify; challenge token cannot be used as access token | 2 tests |
| RBAC | 12 roles, permission matrix, per-organisation roles, cascading hierarchical roles, grant limits (no privilege escalation), expiring adviser access, suspension | `test_users_and_onboarding.py` |
| Invitations | Single-use hashed tokens, expiry, existing-user password proof | 3 tests |
| Church onboarding (12 steps) | Save and resume, validation, completion check, audit of every change | 2 tests + browser run |
| Church dashboard | Traffic lights (with text labels), progress %, outstanding info, deadlines, recent activity | browser run |
| Denomination dashboard | Totals, regional/district breakdown, churches needing help, create region/district/church | test + browser run |
| Eligibility engine | 7 outcomes, reasons, citations, flags, post-2031 projection, professional override with reason | 28 scenario tests incl. all 10 spec scenarios |
| Effective-dated rules engine | Rule sets with versions, effective windows, classification, citations; proposer ≠ approver enforced in API and DB | approval test |
| Annual reporting duties + deadlines | Old vs new (FYE ≥ 30 Sep 2026) thresholds, CIO and company variants, 10-month deadline, reminder schedule | 15 tests |
| Trustee register (basic) | Commission / internal / private field classification; DOB and address hidden without permission | privacy test |
| Audit log | Append-only (UPDATE/DELETE revoked from app role), sensitive fields redacted | append-only test |
| Frontend portal | Login, sign-up, invitation, dashboards, onboarding, eligibility, trustees, compliance, team, audit trail, rules, MFA; responsive; skip link, focus styles, labelled fields | end-to-end browser script |
| Document upload and intake (Phase 2) | Multi-file and ZIP upload; extension allowlist with content sniffing; size, entry-count, ratio, nesting and encryption limits for ZIPs; duplicate detection by SHA-256 | `test_documents.py` intake tests |
| Malware and active-content scanning | ClamAV (clamd or clamscan) in production, enforced at start-up; built-in structural scanner for development (EICAR, executables, PDF scripts/launch/embedded files, Office and ODF macros); blocked uploads audited | scanning test |
| Encrypted original storage + signed links | AES-256-GCM local storage (dev) or S3 with SSE-KMS; HMAC-signed 5-minute links bound to the user, re-checked under RLS on use; PDFs previewed as server-rendered page images, never run in the browser | signed-link test |
| Text, table and OCR extraction | PDF (text + OCR of image-only pages), DOCX, DOC/PPT/ODS via sandboxed LibreOffice, XLSX, XLS, CSV, ODT, RTF, TXT, PPTX, JPG/PNG/TIFF/HEIC via Tesseract with confidence, EML, MSG | sample-document and office-format tests |
| Classification and field extraction | 17 document types with reasons and confidence; per-type fields (constitution, accounts, minutes, safeguarding policy, insurance, affiliation, registration certificate) with page and source line; missing-information and internal-consistency issues | extraction tests |
| Optional AI extraction | Provider interface (Anthropic Claude Opus 5.5 with structured JSON output and server-side fallbacks, or none); off unless the platform configures it AND the church opts in; personal identifiers redacted first; every call logged (counts only); quotes checked against the document and unverified values marked low confidence | fake-provider test, request-shape and refusal test |
| Human verification | Confirm, correct (with note) or reject each value; nothing applied until confirmed; apply to church profile or financial year (source `verified_accounts`) with permission check and audit; discrepancy flags against existing records; document only verified when every value is reviewed | review/apply test |
| Document repository | 10 categories, metadata, search and filters, versions, replacement, archive and restore, expiry dates with 60-day warning, confidentiality levels (internal / confidential / restricted) with role-based visibility, personal values hidden from users who cannot review | repository and confidentiality tests |
| Background worker | `python -m app.worker` with `FOR UPDATE SKIP LOCKED`; inline processing for development | worker test |
| Documents UI | Upload with drag and drop, key-documents checklist, repository table, side-by-side review screen, AI settings and activity log, onboarding step 9 upload, dashboard "Key documents" status | browser run |
| Trustee portal (Phase 3) | Trustees invited to their own Church Trustee account linked to their record; "My trustee tasks" page; trustees confirm their own details; only the trustee can make their declarations | `test_registration.py` |
| Trustee declarations | Eligibility (10 statements based on GOV.UK's automatic disqualification reasons, willingness to act, s.60 false-statement warning) and conflicts of interest; insert-only history with template version, typed signature that must match the trustee record, IP; answers hidden unless a person may view private trustee data; the audit log records the outcome only; disqualification answers flag "needs review" and never decide eligibility | declaration test |
| Church activities | What the church actually does, who benefits, open to the public; the only source for activity and public-benefit wording | journey test |
| Registration application builder | Sections A–H based on CC21b; pre-filled only from the church profile, person-verified document values and financial years, each answer showing its source; hand-entered answers marked; refresh keeps hand-entered answers; one open application per church | journey test + browser run |
| Completeness engine | Blocking / warning / note checks for every section, each labelled Legal requirement, Charity Commission requirement or guidance, Denominational requirement, Recommended good practice or SanctumSure check, with source links; blocks under-£5,000 non-CIO and non-England-and-Wales applications | small-income and jurisdiction test |
| Evidence-bound drafting | Purpose, activities and public-benefit wording built sentence by sentence from recorded facts, each sentence citing its evidence; optional AI rewording is fed only those facts, logged, and any sentence citing evidence it was not given is dropped; refuses to draft without evidence; a person must approve each draft | drafting test |
| Trustee approval workflow | Majority or all trustees; approval bound to the exact version (revision + SHA-256 of the answers); any later change returns the application to draft; administrators who are not trustees cannot approve; typed name must match | journey test + browser run |
| Application pack | ZIP with summary PDF, outstanding-matters checklist and submission steps, confidential trustee-details PDF, structured JSON, and verified supporting documents; needs permission to see private trustee data; download audited | journey test + browser run |
| Manual submission and outcome | SanctumSure never submits. A person records the date and Commission reference after submitting through the Commission's own service (approval required, confirmation tick); "Registered" requires the charity number and an uploaded Commission confirmation; profile status follows | journey test + browser run |
| Denomination dashboard (Phase 4) | Totals for onboarded, eligibility confirmed, applications in preparation and submitted, registered (confirmed vs declared), documents outstanding, overdue, professional review; region and region/district breakdown; 2031 pace (plain arithmetic, labelled as such); church list with search, region filter and "needs help" filters | `test_denominations.py` + browser run |
| Bulk import (CSV, XLSX) | Up to 5,000 churches / 5 MB; header matching by known names then close matches, optional AI on column headings only (never cell values, logged); person confirms the mapping; per-row validation of name, postcode, email, charity number, income, year end, trustees count, country (flags non-England-and-Wales); region/district placement with optional creation of missing units; formula-safe exports | 8 tests + browser run with `sample-data/demo-church-register.csv` |
| Duplicate detection | Same charity number or name+postcode earlier in the file; same charity number, name+postcode or name+town among affiliated churches; charity number already held by any church on the platform (yes/no only, via a security-definer function, so the other church is never revealed). Every possible duplicate needs a person's decision (skip, or create as a separate church); nothing is ever merged | duplicate test |
| Import data minimisation | Raw rows deleted once an import is committed or cancelled; only the summary and per-row outcomes kept; imported charity numbers shown as "declared", not confirmed | test |
| Church invitations | Invite each church's contact during import, or invite a first administrator from the dashboard; pending invitations shown | test + browser run |
| Support assignments | Assign a denominational or regional administrator to support a church; history kept (ended, never deleted); assignee notified | test + browser run |
| Messages to churches | To all, not onboarded, needing help, documents outstanding, or one region/district; in-app notification plus optional email (outbox); reports how many churches have nobody signed up | test + browser run |
| Consolidated reports | CSV, Excel (two sheets) and PDF church registration report; no trustee personal data; download audited | export test + browser run |
| Regional delegation | Regional administrators can import into, message and manage support within their region only | permissions test |
| Docker Compose, CI workflow, env templates | CI runs backend tests on Postgres, builds frontend, dependency audits | — |

## Partially completed

| Feature | What is missing |
|---|---|
| Notifications | Outbox table holds invitation and reset emails (`dev_held` outside production); no email provider, in-app UI or reminder scheduler yet (Phase 5) |
| Trustee declaration form for the Commission | The Commission cannot accept electronic signatures: in-app declarations are for the church's own readiness. The pack tells trustees to sign the Commission's form by hand; SanctumSure does not generate that form |
| Governance records | Conflicts and safeguarding answers are captured in the application; the separate governance module (policies, reviews, risk register) is Phase 5 |
| Platform administration | Super admin can see all orgs via cascading role; no admin UI yet (Phase 7) |
| Support access | Support admins have no tenant access by default; time-limited support grants need a UI and workflow |
| Accessibility | Built to WCAG 2.2 AA patterns; formal audit with assistive technology not done (Phase 8) |

## Outstanding (by phase)

- Phase 2 follow-ups: expiry reminder emails (Phase 5 scheduler), bulk re-classification UI, table extraction for multi-column accounts layouts beyond the first figure on a line, Welsh-language documents, live test of the Anthropic provider with a real key, S3 storage test against a real bucket.
- Phase 3 follow-ups: email delivery of trustee invitations (outbox only until an email provider is configured); trustee resignation workflow; DOCX export of the pack; live test of AI rewording with a real key.
- Phase 4 follow-ups: bulk invitation of churches already on the dashboard; importing legacy .xls/.ods (users are asked to save as .xlsx or .csv); a workflow for an authorised person to link a possible duplicate to an existing church; denomination-level notification templates (Phase 5/7); dashboard performance for very large denominations (each church's status is computed on request; Phase 8 load testing).
- Phase 5: annual compliance workflow, accounts records, annual return preparation, reminder scheduler, policy reviews.
- Phase 6: regulatory knowledge base, RAG assistant with citations, source monitoring.
- Phase 7: plans, Stripe billing, usage metering, support tickets, platform admin UI.
- Phase 8: penetration test, load test, accessibility audit, backup/DR drills, UAT.

## Known defects and limitations

1. Refresh token is held in `sessionStorage`; move to an httpOnly, SameSite cookie via a backend-for-frontend before production.
2. Rate limiter is in-process; needs Redis for multiple API instances.
3. MFA secrets are stored in plain text in the database; encrypt with a KMS-managed key before production.
4. MFA is not yet enforced for administrator roles (`REQUIRE_MFA_FOR_ADMINS` exists but is not wired to a policy).
5. Church-level users cannot see the name of their parent region (RLS hides it); show it via a safe summary field.
6. Charity numbers are not verified against the Register of Charities yet (needs Register API key).
7. Seeded rule sets are marked approved by the system; a regulatory administrator must review and re-approve before go-live (see `docs/03-regulatory-rules.md`).
8. The development scanner is structural only; production refuses to start without ClamAV (`SCANNER=clamav`). ClamAV signatures could not be downloaded in the build container, so ClamAV itself was not exercised by tests.
9. Rules-based field extraction reads the first figure after a label, which suits the common two-column "this year / last year" layout; unusual layouts need the AI provider or manual entry. Every value is still checked by a person.
10. The Anthropic provider was tested against a mocked client only (no API key in the build environment).
11. Legacy .doc/.ppt/.ods need LibreOffice on the worker host; without it those files are stored but marked "could not be read".

12. Bank account numbers and sort codes are deliberately not stored. The pack reminds the church to have them ready for the Commission's form.

## Testing results

- Backend: 105 passed. Phase 4 adds 8 denomination tests (import end to end with every error and duplicate type, missing-unit creation from XLSX, permissions and cross-denomination isolation, AI sees headings only, AI answers limited to real fields, support and messages, year-end and forecast arithmetic, raw-SQL isolation of the 3 new tables). Phase 3 figure was: 97 passed (pytest, real PostgreSQL 16, RLS-restricted role), including 20 Phase 2 document tests and 6 Phase 3 registration tests (full Baptist journey from spec section 24, declarations, drafting without evidence, permissions and tenant isolation of the 5 new tables, small-income and jurisdiction blocks, registered-state checks) plus a guard that every request commits before responding.
- Frontend: production build passes; end-to-end browser script (demo church dashboard, eligibility, onboarding, trustees, compliance, denomination dashboard, fresh sign-up through 12-step onboarding to eligibility, mobile view) passed with no console errors. Phase 2 browser run: upload of six sample documents (DOCX constitution, text and scanned PDF accounts, TXT minutes, PDF policy, PNG certificate), review with confirm/correct/apply, dashboard update, mobile view; no console errors. Screenshots in `docs/screenshots/phase2-*`. Phase 3 browser run on a freshly seeded demo database: invite a trustee from the Trustees page, start the application, edit an answer, add activities, draft and approve the three narratives, the invited trustee accepts, confirms details and makes both declarations (a wrong signature name is rejected), approval requested, three of five trustees approve, pack downloaded (8 files), submission and registration (charity number and uploaded confirmation) recorded, dashboard and mobile view; no console errors other than the deliberate wrong-name rejection. Screenshots in `docs/screenshots/phase3-*`. Phase 4 browser run on a freshly seeded demo database: import of the sample register (mapping suggestions checked, rejection without new units, then creation of a missing district and region, duplicates skipped, invitations sent), dashboard with filters, support assignment, message to churches, Excel and PDF export, mobile view; no console errors. Screenshots in `docs/screenshots/phase4-*`.

## Outstanding dependencies

Anthropic API key and data-processing terms (or another provider); ClamAV signature updates on the worker host; S3 bucket and KMS key (UK region); email provider; Stripe account; Charity Commission Register API key; DPO / legal review of the data protection pack.
