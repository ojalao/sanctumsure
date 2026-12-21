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
| Docker Compose, CI workflow, env templates | CI runs backend tests on Postgres, builds frontend, dependency audits | — |

## Partially completed

| Feature | What is missing |
|---|---|
| Notifications | Outbox table holds invitation and reset emails (`dev_held` outside production); no email provider, in-app UI or reminder scheduler yet (Phase 5) |
| Trustees | No declarations, trustee self-confirmation portal or e-approvals yet (Phase 3) |
| Platform administration | Super admin can see all orgs via cascading role; no admin UI yet (Phase 7) |
| Support access | Support admins have no tenant access by default; time-limited support grants need a UI and workflow |
| Accessibility | Built to WCAG 2.2 AA patterns; formal audit with assistive technology not done (Phase 8) |

## Outstanding (by phase)

- Phase 2: document upload, AV scan, S3 storage, OCR, classification, extraction, verification UI, repository.
- Phase 3: trustee declarations and approvals, governance records, application builder, completeness engine, evidence-bound AI drafting, application pack, manual-submission recording.
- Phase 4: bulk import with AI column mapping and duplicate detection, consolidated report exports.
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

## Testing results

- Backend: 70 passed (pytest, real PostgreSQL 16, RLS-restricted role).
- Frontend: production build passes; end-to-end browser script (demo church dashboard, eligibility, onboarding, trustees, compliance, denomination dashboard, fresh sign-up through 12-step onboarding to eligibility, mobile view) passed with no console errors.

## Outstanding dependencies

GitHub repository (requested from Olu); AI provider account and data-processing terms; OCR provider; S3 bucket and KMS key (UK region); email provider; Stripe account; Charity Commission Register API key; DPO / legal review of the data protection pack.
