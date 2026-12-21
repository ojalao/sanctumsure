# Testing, performance and accessibility results (Phase 8)

All figures were recorded on 21 December 2026 in the build environment: 4 CPU cores, PostgreSQL 16 and the API on one machine. Treat them as relative measures, not production capacity. Repeat them on staging, which matches production.

## 1. Automated tests

`cd backend && pytest -q` runs 142 tests against a real PostgreSQL database, connected as the restricted application role. CI also needs Redis (`REDIS_TEST_URL`), and fails the build on any known-vulnerable Python or npm dependency (`pip-audit`, `npm audit --omit=dev --audit-level=high`).

| Area | Where |
|---|---|
| Authentication, sessions, MFA, lockout, password reset | `test_auth.py`, `test_security_hardening.py` |
| Tenant isolation (raw SQL across every tenant table) | `test_tenant_isolation.py` and each phase's tests |
| **Security sweep** | `test_security_sweep.py`:<br>• every table has row-level security and a policy;<br>• the application role can't bypass it or own tables;<br>• history tables are insert-only;<br>• every organisation-scoped GET route (found from the OpenAPI description, so new routes are covered automatically) is called by another church and must answer 403/404;<br>• forged, unsigned, expired and wrong-type tokens are rejected;<br>• security headers and CORS;<br>• hostile input never causes a server error |
| Eligibility, thresholds, deadlines, rule versioning | `test_eligibility_engine.py`, `test_compliance_engine.py`, `test_assessments_and_rules.py`, `test_compliance.py` |
| Documents, OCR, extraction, review | `test_documents.py` |
| Registration, trustees, approvals, pack | `test_registration.py` |
| Denominations, bulk import, reports | `test_denominations.py`. Includes a check that the bulk dashboard gives exactly the same answer as each church's own dashboard |
| Regulatory assistant and monitoring | `test_regulatory.py` |
| Billing, limits, Stripe webhooks, support | `test_billing.py` |

The church scenarios in spec section 26 are covered in `test_eligibility_engine.py` and `test_assessments_and_rules.py`:

- small independent church;
- qualifying denomination;
- part of a larger charity;
- income below £5k, between £5k and £100k, and above £100k;
- CIO;
- incomplete governing documents;
- overseas trustees;
- several property-holding arrangements.

## 2. Performance

### Large denomination

`python -m app.seed.load_test --churches 10000` creates one demonstration denomination with 10 regions and 10,000 churches. Each church has a profile, a financial year and 0 to 5 trustees, and 60% have finished onboarding. `ops/perf/denomination_dashboard.py` times the dashboard and the exports.

| Endpoint | Before (3,000 churches) | After (3,000) | After (10,000) |
|---|---|---|---|
| Denomination dashboard | 36.7 s | 1.06 s | 4.15 s |
| Register export (CSV) | 36.6 s | 1.24 s | 4.23 s |
| Register export (Excel) | 35.8 s | 1.52 s | 5.13 s |
| Dashboard response size | 1.9 MB | 1.9 MB (gzip about 10x smaller) | 6.4 MB (303 KB gzipped) |

**The cause** was that the dashboard worked out each church's status separately, with about a dozen queries per church.

**The fix** (`load_batch` in `app/services/church.py`) loads every church's data in about ten queries and works out the status in memory. The rules engine is unchanged, and a test proves both paths give identical results. Responses over 2 KB are now gzip-compressed.

Time grows in line with the number of churches. Above roughly 10,000 churches in a single denomination, the next step is paging the church list and keeping the totals as a summary that is updated when church records change. That is listed as a follow-up in the progress register.

### Everyday use

`ops/perf/concurrency.py` sends 400 requests from 20 concurrent clients to a church's dashboard, documents, trustees and notifications, against 2 API workers:

- **86 requests a second**
- **p50 latency:** 222 ms
- **p95 latency:** 349 ms
- **errors:** none

Throughput grows with the number of API instances, because the API holds no state.

## 3. Accessibility (WCAG 2.2 AA)

`e2e/a11y.mjs` signs in as each kind of user and runs axe-core with the WCAG 2.0, 2.1 and 2.2 A/AA rules. It covered 18 pages:

- sign-in and sign-up;
- the church dashboard, registration, documents, trustees, governance, annual compliance, notifications, assistant, billing, support and security pages;
- the denomination dashboard and reports;
- platform administration and regulatory rules;
- the mobile dashboard.

**Result:** one issue was found and fixed (the administration tabs contained a link inside the tab list). After that, there were **0 violations**.

The same run also checks two things about sessions:

- a full page reload keeps you signed in, using the refresh cookie;
- signing out revokes the session, so going back to the app returns to the sign-in page.

**What automated checks can't cover:** a person still needs to test with a screen reader (NVDA and VoiceOver), keyboard-only use of every flow, zoom to 400%, and plain-English content. These are on the production checklist.

## 4. Security testing done, and still needed

**Done:**
- dependency audits (Python: no known vulnerabilities; npm: PostCSS advisory fixed with an override, now 0);
- the security sweep above;
- forged-token tests;
- isolation of the restored backup.

**Still needed before launch:**
- an independent penetration test of the staging environment;
- a review of hosting configuration (network rules, bucket policy, key management) once it exists.
