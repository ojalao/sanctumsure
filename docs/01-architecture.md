# SanctumSure — Architecture and Design Pack (Phase 0)

Status: draft for review · Date: 21 December 2026

This document answers section 29 of the master build prompt: analysis of the
specification, gaps, proposed architecture, data model, system and journey
diagrams, roadmap, third-party dependencies, risks and external integrations.

---

## 1. Specification analysis — what matters most

The specification describes roughly 15 modules. They are not equal. The order
of value and risk is:

1. **Tenant isolation and RBAC.** Everything else stores confidential trustee,
   financial and religious-belief data (UK GDPR Article 9). A leak across
   churches is the single worst failure. Isolation is enforced in PostgreSQL
   with Row-Level Security (RLS), not only in application code.
2. **Eligibility engine.** The commercial hook (31 March 2031). Must be correct,
   explainable, cited, and overridable by a professional with a reason.
3. **Effective-dated rules engine.** Thresholds change (they changed on
   30 September 2026). All legal numbers live in data, never in code paths.
4. **Document intelligence with human verification.** The largest build effort
   and the largest data-protection exposure (documents go to an AI provider).
5. **Registration application builder and approval workflow.**
6. **Denominational portal and bulk onboarding.** The scale and revenue lever.
7. **Annual compliance and deadlines.**
8. Regulatory assistant, monitoring, billing, platform admin.

## 2. Gaps and assumptions (missing technical or regulatory information)

| # | Gap | Assumption made / action |
|---|-----|--------------------------|
| G1 | No Charity Commission submission API is published for registration applications. | Build a guided manual-submission pack. The app records the submission reference typed by the user. No "submitted" or "registered" state without a recorded reference/decision. To be re-checked before Phase 3 ships. |
| G2 | The Register of Charities has a public data extract and a Register API (developer portal) for *looking up* charities. | Use it later for "already registered" checks and duplicate detection, behind a feature flag, once API terms and keys are obtained. |
| G3 | The exact list of bodies in Schedule 2 of the 1996 Regulations must be held as data and reviewed. | Seeded from the Commission's "Excepted charities" guidance; flagged as *requires regulatory-administrator verification* before go-live. |
| G4 | Thresholds for charitable companies differ (Companies Act audit regime interacts with Charities Act). | Company rules are stored as a separate rule set and marked *requires professional confirmation*; the engine reports "professional review" rather than guessing. |
| G5 | Scotland (OSCR) and Northern Ireland (CCNI) regimes. | Out of jurisdiction outcome for v1; architecture allows a jurisdiction key on every rule. |
| G6 | Lawful basis / Article 9 condition per processing purpose. | Draft Record of Processing Activities in the data protection pack; needs sign-off by the business's DPO or adviser. |
| G7 | AI provider, OCR provider, email/SMS provider, payment provider accounts. | All behind provider interfaces with local/dev fallbacks; nothing pretends to be live. |
| G8 | Electronic signature legal sufficiency for trustee declarations. | Record click-to-approve with identity, timestamp, IP, document hash. Wet-ink upload supported where the Commission's process needs it. |
| G9 | Hosting region and data residency. | UK region (e.g. AWS eu-west-2 London) assumed. |
| G10 | Pricing figures for tiers. | Configurable plan table; no prices invented. |

## 3. Technology stack

| Layer | Choice | Why |
|---|---|---|
| Frontend | Next.js (App Router), React, TypeScript, Tailwind CSS | As recommended in the spec; good accessibility tooling; SSR for portals. |
| Backend API | Python 3.12+ FastAPI, SQLAlchemy 2, Pydantic v2 | Python is the natural home for OCR/AI/document parsing; one language for API and workers. |
| Database | PostgreSQL 16 with Row-Level Security | Database-level tenant isolation, JSONB for extraction payloads, effective-dated rules. |
| Migrations | Alembic | Versioned schema plus RLS policies in migrations. |
| Background jobs | PostgreSQL queue (`FOR UPDATE SKIP LOCKED`) with `python -m app.worker` (Phase 2); move to Redis-backed queue if volume needs it | Queue-based document processing, reminders, monitoring. One less moving part at launch. |
| Object storage | S3-compatible (AWS S3 / MinIO in dev), SSE-KMS, versioning on | Signed, time-limited URLs only. |
| Malware scanning | ClamAV sidecar (dev) / cloud AV (prod) | Files are quarantined until clean. |
| OCR | Tesseract (dev) / AWS Textract or Azure Document Intelligence (prod) behind an interface | Vendor-neutral. |
| LLM | Provider interface (Anthropic Claude by default, others pluggable) with zero-retention terms | Extraction, classification, drafting, RAG assistant. |
| Search / RAG | PostgreSQL pgvector | Avoids another datastore at first. |
| Email / SMS | Provider interface (e.g. Postmark/SES, Twilio) with a dev "outbox" table | Nothing is "sent" in dev; outbox is visible. |
| Payments | Stripe Billing (Phase 7, built; off until keys are set) | Checkout, customer portal, subscriptions, invoices, signed webhooks. Invoice billing recorded by platform administrators as the alternative. |
| Auth | First-party: Argon2id password hashing, short-lived JWT access tokens + rotating refresh tokens, TOTP MFA | Keeps tenant claims in our control; SSO (OIDC/SAML) can be added for denominations. |
| Infra | Docker images, CI on GitHub Actions, IaC (Terraform) | Containerised deployment, dependency scanning (pip-audit, npm audit, Trivy). |

The product name is held in configuration (`PRODUCT_NAME`, `PRODUCT_TAGLINE`)
and read by API and UI.

## 4. System architecture

```mermaid
flowchart LR
  subgraph Clients
    CP[Church portal]
    DP[Denomination portal]
    AP[Adviser portal]
    PA[Platform admin]
    TP[Trustee portal]
  end
  CP & DP & AP & PA & TP --> FE[Next.js frontend]
  FE -->|HTTPS, JWT| API[FastAPI API]
  API -->|SET LOCAL app.user_id| PG[(PostgreSQL + RLS)]
  API --> S3[(Encrypted object storage)]
  API --> Q[[Job queue]]
  Q --> W1[Document worker: AV scan, OCR, parse, classify, extract]
  Q --> W2[Notification worker: email, SMS, in-app]
  Q --> W3[Scheduler: deadlines, reminders, rule monitoring]
  W1 --> AV[Malware scanner]
  W1 --> OCR[OCR provider]
  W1 & API --> LLM[LLM provider interface]
  W3 --> SRC[GOV.UK / legislation.gov.uk feeds]
  API --> PAY[Stripe]
  W2 --> MAIL[Email / SMS provider]
  W1 & W2 & W3 --> PG
```

### Tenant isolation model

- Every tenant-owned row carries `organisation_id`.
- Organisations form a tree: Platform → Denomination → Region → District →
  Church. Advisers are their own organisation type with explicit, expiring
  grants to client churches.
- A **membership** links a user to an organisation with a role. Hierarchical
  roles (Denomination/Regional administrator) cascade to descendants; church
  roles do not cascade.
- The API opens each request's transaction as the low-privilege `sanctumsure_app`
  database role and runs `SET LOCAL app.user_id = '<uuid>'`.
- RLS policies call `app_can_access_org(organisation_id)`, a `SECURITY DEFINER`
  function that resolves memberships and the organisation path. A bug in an
  API filter therefore still cannot return another church's rows.
- Platform support staff do not get blanket access: support access to a church
  requires a time-limited, audited "support session" grant.

## 5. Data model

Full entity list (all from section 21 of the spec, grouped). Phase 1 tables are
marked **P1**; the rest are introduced in their phase's migration.

```mermaid
erDiagram
  ORGANISATION ||--o{ ORGANISATION : "parent of"
  ORGANISATION ||--o| CHURCH_PROFILE : "is (type=church)"
  USER ||--o{ MEMBERSHIP : has
  ORGANISATION ||--o{ MEMBERSHIP : grants
  ORGANISATION ||--o{ INVITATION : issues
  USER ||--o{ LOGIN_EVENT : records
  ORGANISATION ||--o{ AUDIT_LOG : scopes
  CHURCH_PROFILE ||--o{ TRUSTEE : has
  TRUSTEE ||--o{ TRUSTEE_DECLARATION : signs
  CHURCH_PROFILE ||--o{ REGISTRATION_ASSESSMENT : has
  REGULATORY_RULE_SET ||--o{ REGULATORY_RULE : contains
  REGISTRATION_ASSESSMENT }o--|| REGULATORY_RULE_SET : "evaluated under"
  CHURCH_PROFILE ||--o{ FINANCIAL_YEAR : reports
  FINANCIAL_YEAR ||--o| COMPLIANCE_YEAR : drives
  COMPLIANCE_YEAR ||--o{ DEADLINE : has
  CHURCH_PROFILE ||--o{ DOCUMENT_RECORD : owns
  DOCUMENT_RECORD ||--o{ DOCUMENT_VERSION : versions
  DOCUMENT_VERSION ||--o{ DOCUMENT_EXTRACTION : yields
  CHURCH_PROFILE ||--o{ REGISTRATION_APPLICATION : prepares
  REGISTRATION_APPLICATION ||--o{ APPLICATION_DOCUMENT : bundles
  REGISTRATION_APPLICATION ||--o{ APPLICATION_APPROVAL : approved_by
  CHURCH_PROFILE ||--o{ POLICY : holds
  POLICY ||--o{ POLICY_REVIEW : reviewed
  CHURCH_PROFILE ||--o{ SAFEGUARDING_RECORD : keeps
  CHURCH_PROFILE ||--o{ CONFLICT_OF_INTEREST : declares
  ORGANISATION ||--o{ SUBSCRIPTION : pays
  SUBSCRIPTION ||--o{ PAYMENT : has
  REGULATORY_SOURCE ||--o{ REGULATORY_UPDATE : publishes
```

Mapping to the spec's entity names:

| Spec entity | Table | Phase |
|---|---|---|
| PlatformUsers | `users` | P1 |
| Organisations, Denominations, Regions, Districts, Churches | `organisations` (typed tree) + `church_profiles` | P1 |
| ChurchRelationships | `organisations.parent_id` + `org_relationships` (affiliation evidence, adviser links) | P1 |
| UserRoles, UserPermissions | `memberships` (role) + `role_permissions` (code-defined matrix, overridable per org) | P1 |
| AuditLogs | `audit_logs` (append-only; UPDATE and DELETE revoked) | P1 |
| RegulatoryRules | `regulatory_rule_sets` + `regulatory_rules` (effective-dated, approval-gated) | P1 |
| RegistrationAssessments | `registration_assessments` | P1 |
| FinancialYears, ComplianceRecords | `financial_years`, `compliance_years`, `deadlines` | P1 (engine), P5 (workflow) |
| ChurchTrustees, TrusteeDeclarations | `trustees`, `trustee_declarations` | P1 (basic), P3 |
| DocumentRecords, DocumentVersions, DocumentExtractions, GoverningDocuments | `document_records`, `document_versions`, `document_extractions` | P2 |
| RegistrationApplications, ApplicationDocuments, ApplicationApprovals, CharitablePurposes, ChurchActivities | as named | P3 |
| Accounts, AnnualReturns, AnnualReports, FinancialRecords | as named | P5 |
| Policies, PolicyReviews, SafeguardingRecords, ConflictsOfInterest | as named | P3/P5 |
| Notifications | `notifications`, `notification_templates`, `outbox` | P1 (in-app), P5 |
| RegulatorySources, RegulatoryUpdates | as named | P6 |
| Subscriptions, Payments, SupportTickets | as named | P7 |

## 6. Main user journeys

### 6.1 Independent church registration (spec section 24)

```mermaid
sequenceDiagram
  actor A as Church administrator
  participant P as Portal
  participant E as Eligibility engine
  participant D as Document pipeline
  actor T as Trustees
  A->>P: Sign up, create church workspace
  A->>P: Onboarding wizard (12 steps, save and resume)
  P->>E: Assess (answers + active rule set)
  E-->>P: Outcome + reasons + citations
  A->>P: Upload constitution, accounts, policies
  P->>D: Scan, OCR, classify, extract
  D-->>A: Extracted fields with source + confidence
  A->>P: Confirm / correct / reject each field
  A->>T: Invite five trustees
  T->>P: Verify details, sign declarations
  P-->>A: Completeness report (missing items)
  P->>P: AI drafts answers from verified facts only
  T->>P: Approve application pack
  A->>P: Submits via Commission's online service, records reference
  A->>P: Records decision + registration number
  P->>P: Activates annual compliance and reminders
```

### 6.2 Denomination bulk onboarding

```mermaid
flowchart TD
  U[Upload CSV/XLSX register] --> M[AI-assisted column mapping]
  M --> V[Validation + duplicate detection]
  V -->|issues| R[Review screen: fix / skip / mark duplicate]
  V -->|clean| I[Import as 'not onboarded' churches]
  R --> I
  I --> INV[Invite church administrators]
  INV --> DASH[Consolidated dashboard by region/district]
```

### 6.3 Annual compliance cycle

```mermaid
flowchart LR
  FYE[Financial year end] --> OPEN[Open compliance year]
  OPEN --> REQ[Engine: which duties apply under rule set effective at FYE]
  REQ --> DL[Deadlines: annual return FYE + 10 months]
  DL --> REM[Reminders 90/60/30/14/0/overdue]
  REQ --> TASKS[Accounts, TAR, IE/audit, annual return tasks]
  TASKS --> APPROVE[Trustee approval]
  APPROVE --> REC[Record submission reference]
  REC --> ARCH[Archive + schedule next year]
```

## 7. Development roadmap

| Phase | Scope | Exit criteria |
|---|---|---|
| 0 | This design pack | Reviewed by Olu |
| 1 | Auth (Argon2id, JWT, refresh, TOTP MFA, lockout), org hierarchy, RLS, RBAC, invitations, onboarding wizard API + UI, dashboards, audit log, **plus** eligibility engine and effective-dated rules (pulled forward: it is the hook) | Tenant-isolation tests pass at DB level; 10 spec scenarios pass |
| 2 | Document upload, AV scan, storage, OCR, classification, extraction, verification UI, repository | Upload→verify→structured record for constitution and accounts |
| 3 | Trustees + declarations, governance records, application builder, completeness engine, AI drafting (evidence-bound), approvals, manual submission pack | Section 24 journey end-to-end |
| 4 | Denomination portal, regions/districts UI, bulk import with mapping and duplicates, consolidated reports | Import 1,000-row register; regional dashboard |
| 5 | Annual compliance workflow, accounts, annual return prep, reminders, policy reviews | Deadline and threshold tests across rule versions |
| 6 | Regulatory knowledge base (RAG with citations), assistant, monitoring of sources, rule change approval | Answers cite official URLs; rule changes require approval |
| 7 | Plans, Stripe billing, usage metering, support tickets, platform admin | Trial→paid→cancel flows on Stripe test mode |
| 8 | Security testing (OWASP ASVS L2), load test, a11y audit (WCAG 2.2 AA), backup/DR drills, UAT | Production checklist signed off |

## 8. Third-party services and dependencies

| Service | Purpose | Needed by | Status in build |
|---|---|---|---|
| PostgreSQL 16 (managed, UK) | Primary DB | P1 | Local in dev |
| S3-compatible storage + KMS | Documents | P2 | MinIO / local disk adapter in dev |
| ClamAV or cloud AV | Malware scan | P2 | ClamAV container |
| OCR (Textract / Azure DI / Tesseract) | Scanned docs | P2 | Tesseract in dev |
| LLM provider (Claude via API with zero data retention) | Extraction, drafting, assistant | P2/P3/P6 | Interface + deterministic stub when no key |
| LibreOffice headless | DOC/RTF/ODT/PPT conversion | P2 | Container |
| Email (SES/Postmark), SMS (Twilio) | Notifications | P5 | Outbox table in dev |
| Stripe | Billing | P7 | Test mode keys required |
| Charity Commission Register API | Lookups, duplicates | P4 | Requires API key; feature-flagged |
| Charity Commission online registration service | Submission | P3 | **Manual only** (no API assumed) |

## 9. Security and compliance risks

| Risk | Impact | Mitigation |
|---|---|---|
| Cross-tenant data leak | Severe (Art. 9 data) | RLS on every tenant table, app role without BYPASSRLS, automated isolation tests in CI |
| Religious belief = special category data | Regulatory | Per-purpose lawful basis + Art. 9 condition register; Art. 9(2)(d) limited to members/regular contacts and no external disclosure without consent; DPIA before launch |
| Documents sent to AI providers | Confidentiality | Zero-retention contracts, redaction of DOB/addresses/bank before LLM where not needed, AI processing log, opt-out per org |
| AI hallucinated extraction or legal answer | Wrong filings | Human verification mandatory, confidence + source location, evidence-bound drafting, citations, "uncertain" responses |
| Malicious uploads | Compromise | Type sniffing, size limits, ZIP bomb limits, AV scan, quarantine bucket, no inline execution |
| Account takeover | Data leak | Argon2id, MFA (mandatory for admins), lockout + rate limiting, login history, refresh-token rotation and reuse detection |
| Regulatory rule drift | Wrong advice | Effective-dated rules, approval workflow, monitoring of sources, versioned assessments |
| Implying submission/registration | Misleading customers | State machine forbids "submitted/registered" without recorded reference/decision |
| Over-collection on safeguarding | Harm | Schema excludes case details; free-text fields carry warnings |

## 10. Features requiring external integration

1. Charity Commission online services (manual-submission pack; no API assumed).
2. Charity Commission Register API (lookups, "already registered", duplicates).
3. AI/LLM and OCR providers.
4. Malware scanning.
5. Email and SMS delivery.
6. Stripe billing.
7. Regulatory source monitoring (GOV.UK content API / Atom feeds, legislation.gov.uk feeds).
8. Optional: SSO for large denominations (OIDC/SAML), e-signature provider.

Each is behind an interface with a documented development fallback.
