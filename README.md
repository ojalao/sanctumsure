# SanctumSure

**Simplifying Church Charity Registration, Governance and Annual Compliance.**

SanctumSure is a multi-tenant SaaS platform that helps church charities in England and Wales, their
denominations and professional advisers prepare for charity registration (the temporary church
exception ends on 31 March 2031) and manage ongoing compliance.

The product name is configuration (`PRODUCT_NAME`, `NEXT_PUBLIC_PRODUCT_NAME`).

> SanctumSure is a regulatory guidance and preparation tool. It is not legal advice, and it does
> not submit anything to the Charity Commission.

## Status

All eight phases are built and tested: foundation, document intelligence, registration,
the denomination portal, annual compliance with governance, reminders and notifications,
the regulatory assistant with its knowledge base and source monitoring, plans, billing and support,
and production hardening. What still has to happen in a real hosting environment before launch
(penetration test, data protection sign-off, Stripe and email set-up and so on) is in
[docs/09-production-checklist.md](docs/09-production-checklist.md).
Run `python -m app.worker` beside the API to process uploads in the background, send
reminders hourly (or run `python -m app.services.reminders` daily from a scheduler) and, with
`REGULATORY_MONITOR_ENABLED=true`, check monitored GOV.UK pages for changes once a day. See [docs/02-progress-register.md](docs/02-progress-register.md).

## Repository layout

```
backend/    FastAPI API, SQLAlchemy models, Alembic migrations (incl. RLS), engines, tests
frontend/   Next.js (App Router) + TypeScript + Tailwind portal
docs/       Architecture, progress register, regulatory rules, security, API reference,
            operations, test results, data protection, production checklist, user manuals (docs/manuals)
deploy/     Database bootstrap SQL, backup / restore / verify scripts (deploy/backup)
ops/perf/   Load-test timing scripts (data from `python -m app.seed.load_test`)
e2e/        Accessibility scan (axe-core) against a running demo
```

### Documentation

| Document | For |
|---|---|
| [01 Architecture](docs/01-architecture.md) | Design, data model, journeys, roadmap |
| [02 Progress register](docs/02-progress-register.md) | What's done, partial, outstanding; known limitations; test results |
| [03 Regulatory rules](docs/03-regulatory-rules.md) | Every legal figure and its source |
| [04 Security](docs/04-security.md) | Security controls |
| [05 API](docs/05-api.md) | Endpoints and conventions ([OpenAPI](docs/api/openapi.json)) |
| [06 Deployment and operations](docs/06-deployment-and-operations.md) | Production set-up, backups, restore drill, disaster recovery, incidents |
| [07 Testing and performance](docs/07-testing-and-performance.md) | Test coverage, performance, accessibility results |
| [08 Data protection](docs/08-data-protection.md) | Records of processing, Article 9, rights, DPIA outline (draft for sign-off) |
| [09 Production checklist](docs/09-production-checklist.md) | Go-live sign-off |
| [Church guide](docs/manuals/church-user-manual.md) · [Denomination guide](docs/manuals/denomination-admin-manual.md) · [Platform admin guide](docs/manuals/platform-admin-manual.md) | User manuals |

## Run locally

Requirements: Python 3.12+, Node 22, PostgreSQL 16 (or Docker). For reading documents: Tesseract
(`tesseract-ocr`, English data), libmagic, and LibreOffice for legacy .doc/.ppt/.ods files. In
production, ClamAV (`clamd`) is required for upload scanning.

```bash
# 1. Database roles (once, as a superuser)
psql -U postgres -f deploy/init-db.sql
psql -U postgres -c "CREATE DATABASE sanctumsure_test OWNER sanctumsure_owner;"
psql -U postgres -d sanctumsure_test -c "CREATE EXTENSION citext; CREATE EXTENSION pgcrypto;"
psql -U postgres -c "ALTER ROLE sanctumsure_owner CREATEDB;"

# 2. Backend
cd backend
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env            # edit passwords and JWT_SECRET
alembic upgrade head
python -m app.seed.seed --demo  # platform root, approved rule sets, demo data
uvicorn app.main:app --reload   # http://localhost:8000/api/docs

# 3. Frontend
cd ../frontend
npm install && npm run dev      # http://localhost:3000
```

Or: `docker compose up --build`.

### Sample documents

`python -m app.seed.sample_documents ../sample-documents` (from `backend/`) writes fictional
documents for the demo church: a constitution (DOCX), accounts (text PDF and a scanned PDF),
trustee minutes (TXT), a safeguarding policy (PDF) and a denominational membership certificate
(PNG photo). Upload them on the Documents page to try extraction and review.

### Optional AI extraction

Documents are always read with SanctumSure's built-in rules. To add Claude as well, set
`LLM_PROVIDER=anthropic` and provide credentials on the server (`ant auth login` or
`ANTHROPIC_API_KEY`), then a church administrator turns on "AI reading" for their church.
Requests use `claude-opus-5-5` with structured output and server-side fallbacks on refusal enabled.

The same setting turns on AI answers in "Ask about charity rules". Without it, the assistant
shows the most relevant knowledge-base entries instead. Either way, answers only use
SanctumSure's reviewed summaries of official sources and the active rules, every paragraph
links to its source, and personal details are removed from questions before they are sent.

### Sample church register

`sample-data/demo-church-register.csv` is a fictional register for trying the bulk import as
`denomination.admin@demo.sanctumsure.example`. It deliberately includes duplicates, bad values and
an unknown region; see `sample-data/README.md`.

### Billing

New churches get a 30-day trial. Card payments are off until `STRIPE_SECRET_KEY` and
`STRIPE_WEBHOOK_SECRET` are set; until then platform administrators record subscriptions and
invoices for customers paying by invoice. To switch cards on: create a product and monthly and
yearly prices for each plan in Stripe, paste the price ids on Platform administration → Plans, and
point a Stripe webhook at `https://<your-domain>/api/billing/webhook` with the events
`checkout.session.completed`, `customer.subscription.*` and `invoice.*`. For local testing,
`stripe listen --forward-to localhost:8000/api/billing/webhook` prints the webhook secret to use.

### Demo accounts (demonstration data only)

All share the password `Demo-Password-2026!`. Every demo organisation is flagged `is_demo` and
shown with a "Demonstration data" label.

| Email | Role |
|---|---|
| church.admin@demo.sanctumsure.example | Church Administrator, Grace Baptist Church (excepted, £64k) |
| denomination.admin@demo.sanctumsure.example | Denomination Administrator, Demo Baptist Association (2 regions, 3 churches) |
| independent.admin@demo.sanctumsure.example | Church Administrator, independent church (onboarding not started, on a Starter trial) |
| trustee1@church.example.org … trustee5@church.example.org | Grace Baptist trustees. Invite them from the Trustees page first; in development the invitation link is shown on screen instead of being emailed |
| platform.admin@demo.sanctumsure.example | Platform Super Administrator (Platform administration, plans, billing) |
| support@demo.sanctumsure.example | Platform Support Administrator (support queue; view-only administration) |
| rules.one@ / rules.two@demo.sanctumsure.example | Regulatory Administrators (two needed to approve a rule change) |

## Tests

```bash
cd backend && pytest -q     # 143 tests (needs Redis for one test: REDIS_TEST_URL, default redis://127.0.0.1:6379/15): engines, auth, MFA, RBAC, RLS tenant isolation, documents, API flows
```

The tests run against a real PostgreSQL database as the RLS-restricted application role.
