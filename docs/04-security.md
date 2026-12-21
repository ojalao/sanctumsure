# Security and data protection (Phase 1 state)

## Controls implemented

- **Tenant isolation in the database.** RLS policies on all tenant tables call `app_can_access_org()` /
  `app_can_access_path()` (SECURITY DEFINER, pinned `search_path`). The API connects as
  `sanctumsure_app`, which does not own the tables and has no BYPASSRLS. Without a user context the
  role sees nothing. Tests prove cross-tenant reads and writes fail even with raw SQL.
- **No tenant enumeration.** Inaccessible organisations return 404, not 403.
- **Passwords:** Argon2id, 12+ characters, deny-list, timing-equalised unknown-user path.
- **Sessions:** 15-minute JWT access tokens; rotating refresh tokens stored hashed; reuse revokes the family; reset revokes all.
- **MFA:** TOTP; separate short-lived challenge token type.
- **Abuse:** rate limits on login, sign-up, MFA and reset; account lockout after 5 failures; login history.
- **Least privilege:** per-organisation roles; grant limits prevent escalation; adviser access can expire;
  support staff have no tenant access by default.
- **Audit:** append-only (UPDATE/DELETE revoked); DOB, address, secrets redacted from audit payloads.
- **Personal data minimisation:** trustee DOB and home address hidden from roles without `trustees.view_private`.
- **Headers:** nosniff, frame deny, referrer policy, no-store; HSTS in production; API docs disabled in production.
- **Secrets:** environment variables only; production refuses the default JWT secret; nothing sensitive in the frontend.

## Before production (tracked in the progress register)

httpOnly cookie sessions, Redis rate limiting, KMS-encrypted MFA secrets, enforced admin MFA, WAF,
encrypted backups with restore drills, dependency and container scanning gates, penetration test.

## Data protection notes

Religious affiliation is special category data (UK GDPR Art. 9). A per-purpose register of lawful
basis and Article 9 condition is required; Art. 9(2)(d) (not-for-profit bodies) covers processing by
the church about members and regular contacts only, and not disclosure outside the body without
consent, so it cannot be relied on by SanctumSure as a processor's basis for everything. A draft
Record of Processing Activities and DPIA are Phase 8 deliverables and need sign-off by the business's
data protection adviser.
