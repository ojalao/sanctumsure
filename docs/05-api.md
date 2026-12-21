# API reference

SanctumSure's API is REST over JSON. The full machine-readable description is [`docs/api/openapi.json`](api/openapi.json) (OpenAPI 3.1), regenerated from the code with:

```bash
cd backend && python -c "import json; from app.main import app; print(json.dumps(app.openapi(), indent=1))" > ../docs/api/openapi.json
```

In development the interactive explorer is at `http://localhost:8000/api/docs`. It is switched off in production.

## Conventions

- **Authentication.** `POST /api/auth/login` returns a 15-minute access token, sent as `Authorization: Bearer <token>`. The refresh token is set as an httpOnly `ss_refresh` cookie on `/api/auth` and is never in the body; `POST /api/auth/refresh` swaps it for a new pair. Accounts with two-step verification get `mfa_required` and a `challenge_token` to send to `/api/auth/mfa/verify`.
- **Tenancy.** Every organisation-scoped route checks the caller's role for that organisation, and the database applies row-level security as well. Organisations you can't reach answer **404**, not 403, so their existence isn't revealed.
- **Errors.** `detail` is a sentence for people, or an object with `message` and a `code` such as `mfa_required` (403) or `billing` (402, a plan limit).
- **Commit before response.** A 2xx response means the change is saved.
- **Rate limits.** Sign-in, sign-up, MFA, password reset and the regulatory assistant are rate limited (429).
- **Webhooks.** `POST /api/billing/webhook` accepts Stripe events with a valid `Stripe-Signature` only.

## Endpoints (165 operations)

### Annual compliance

| Method | Path | Summary |
|---|---|---|
| GET | `/api/churches/{org_id}/compliance/settings` | Get Settings |
| PUT | `/api/churches/{org_id}/compliance/settings` | Put Settings |
| GET | `/api/churches/{org_id}/compliance/years` | List Years |
| POST | `/api/churches/{org_id}/compliance/years` | Open Year |
| GET | `/api/compliance-years/{year_id}` | Get Year |
| PUT | `/api/compliance-years/{year_id}/approval-rule` | Set Rule |
| POST | `/api/compliance-years/{year_id}/approvals` | Record Approval |
| POST | `/api/compliance-years/{year_id}/archive` | Archive Year |
| PUT | `/api/compliance-years/{year_id}/documents` | Set Documents |
| POST | `/api/compliance-years/{year_id}/request-approval` | Request Approval |
| DELETE | `/api/compliance-years/{year_id}/steps/{key}` | Reopen Step |
| POST | `/api/compliance-years/{year_id}/steps/{key}` | Complete Step |
| POST | `/api/compliance-years/{year_id}/submission` | Record Submission |
| GET | `/api/compliance-years/{year_id}/summary.docx` | Download Summary |
| PUT | `/api/compliance-years/{year_id}/tar` | Edit Tar |
| GET | `/api/compliance-years/{year_id}/tar.docx` | Download Tar |
| POST | `/api/compliance-years/{year_id}/tar/draft` | Draft Tar |
| POST | `/api/compliance-years/{year_id}/tar/reviewed` | Tar Reviewed |
| POST | `/api/compliance-years/{year_id}/withdraw-approval` | Withdraw Approval |

### Auth

| Method | Path | Summary |
|---|---|---|
| POST | `/api/auth/invitations/accept` | Accept Invitation |
| POST | `/api/auth/login` | Login |
| POST | `/api/auth/logout` | Logout |
| GET | `/api/auth/me` | Me |
| POST | `/api/auth/mfa/enable` | Mfa Enable |
| POST | `/api/auth/mfa/setup` | Mfa Setup |
| POST | `/api/auth/mfa/verify` | Mfa Verify |
| POST | `/api/auth/password-reset/confirm` | Password Reset Confirm |
| POST | `/api/auth/password-reset/request` | Password Reset Request |
| POST | `/api/auth/refresh` | Refresh |
| POST | `/api/auth/signup` | Signup |

### Billing

| Method | Path | Summary |
|---|---|---|
| POST | `/api/billing/webhook` | Webhook |
| GET | `/api/orgs/{org_id}/billing` | Billing Summary |
| POST | `/api/orgs/{org_id}/billing/cancel` | Cancel |
| POST | `/api/orgs/{org_id}/billing/checkout` | Checkout |
| POST | `/api/orgs/{org_id}/billing/portal` | Portal |
| GET | `/api/plans` | Plans |

### Churches

| Method | Path | Summary |
|---|---|---|
| GET | `/api/churches/{org_id}/assessments` | List Assessments |
| POST | `/api/churches/{org_id}/assessments` | Run Assessment |
| POST | `/api/churches/{org_id}/assessments/{assessment_id}/override` | Override Assessment |
| GET | `/api/churches/{org_id}/compliance/duties` | Compliance Duties |
| GET | `/api/churches/{org_id}/dashboard` | Church Dashboard |
| GET | `/api/churches/{org_id}/financial-years` | List Financial Years |
| PUT | `/api/churches/{org_id}/financial-years` | Upsert Financial Year |
| GET | `/api/churches/{org_id}/onboarding` | Get Onboarding |
| PATCH | `/api/churches/{org_id}/onboarding` | Save Onboarding |
| POST | `/api/churches/{org_id}/onboarding/complete` | Complete Onboarding |
| GET | `/api/churches/{org_id}/trustees` | List Trustees |
| POST | `/api/churches/{org_id}/trustees` | Add Trustee |

### Denominations

| Method | Path | Summary |
|---|---|---|
| POST | `/api/denominations/churches/{church_id}/invite-admin` | Invite Church Admin |
| PUT | `/api/denominations/churches/{church_id}/support` | Assign Support |
| GET | `/api/denominations/{org_id}/dashboard` | Denomination Dashboard |
| GET | `/api/denominations/{org_id}/imports` | List Imports |
| POST | `/api/denominations/{org_id}/imports` | Upload Import |
| GET | `/api/denominations/{org_id}/messages` | List Messages |
| POST | `/api/denominations/{org_id}/messages` | Send Message |
| GET | `/api/denominations/{org_id}/report.{fmt}` | Export Report |
| GET | `/api/denominations/{org_id}/support-people` | Support People |
| GET | `/api/imports/{batch_id}` | Get Import |
| POST | `/api/imports/{batch_id}/cancel` | Cancel Import |
| POST | `/api/imports/{batch_id}/commit` | Commit Import |
| PUT | `/api/imports/{batch_id}/mapping` | Set Mapping |

### Documents

| Method | Path | Summary |
|---|---|---|
| GET | `/api/churches/{org_id}/ai-settings` | Get Ai Settings |
| PUT | `/api/churches/{org_id}/ai-settings` | Set Ai Settings |
| GET | `/api/churches/{org_id}/documents` | List Documents |
| POST | `/api/churches/{org_id}/documents` | Upload Documents |
| GET | `/api/churches/{org_id}/documents/summary` | Documents Summary |
| GET | `/api/document-versions/{version_id}/link` | File Link |
| GET | `/api/document-versions/{version_id}/pages` | Version Pages |
| GET | `/api/documents/{doc_id}` | Get Document |
| PATCH | `/api/documents/{doc_id}` | Update Document |
| POST | `/api/documents/{doc_id}/archive` | Archive Document |
| POST | `/api/documents/{doc_id}/mark-verified` | Mark Verified |
| POST | `/api/documents/{doc_id}/reprocess` | Reprocess Document |
| POST | `/api/documents/{doc_id}/versions` | Replace Document |
| PATCH | `/api/extracted-fields/{field_id}` | Review Field |
| POST | `/api/extracted-fields/{field_id}/apply` | Apply Extracted |
| GET | `/api/files/{token}` | Download |

### Governance

| Method | Path | Summary |
|---|---|---|
| GET | `/api/churches/{org_id}/governance` | Governance |
| POST | `/api/churches/{org_id}/insurance` | Add Insurance |
| POST | `/api/churches/{org_id}/policies` | Add Policy |
| GET | `/api/churches/{org_id}/policy-templates/{key}.docx` | Download Template |
| POST | `/api/churches/{org_id}/risks` | Add Risk |
| PUT | `/api/churches/{org_id}/safeguarding` | Put Safeguarding |
| POST | `/api/churches/{org_id}/safeguarding/actions` | Add Action |
| POST | `/api/churches/{org_id}/safeguarding/actions/{action_id}/done` | Complete Action |
| POST | `/api/churches/{org_id}/serious-incidents` | Add Incident |
| PUT | `/api/insurance/{record_id}` | Edit Insurance |
| PATCH | `/api/policies/{policy_id}` | Edit Policy |
| POST | `/api/policies/{policy_id}/adopt` | Adopt Policy |
| POST | `/api/policies/{policy_id}/retire` | Retire Policy |
| POST | `/api/policies/{policy_id}/reviews` | Review Policy |
| PUT | `/api/risks/{risk_id}` | Edit Risk |
| PATCH | `/api/serious-incidents/{incident_id}` | Decide Incident |

### Notifications

| Method | Path | Summary |
|---|---|---|
| GET | `/api/me/notifications` | My Notifications |
| POST | `/api/me/notifications/read-all` | Mark All Read |
| POST | `/api/me/notifications/{notification_id}/read` | Mark Read |

### Organisations

| Method | Path | Summary |
|---|---|---|
| GET | `/api/orgs` | List Orgs |
| GET | `/api/orgs/{org_id}` | Get Org |
| GET | `/api/orgs/{org_id}/audit` | Audit Trail |
| GET | `/api/orgs/{org_id}/children` | Children |
| POST | `/api/orgs/{org_id}/children` | Create Child |
| POST | `/api/orgs/{org_id}/invitations` | Invite |
| GET | `/api/orgs/{org_id}/members` | Members |
| PATCH | `/api/orgs/{org_id}/members/{membership_id}` | Update Member |
| GET | `/api/orgs/{org_id}/members/{user_id}/logins` | Login History |
| GET | `/api/orgs/{org_id}/my-permissions` | My Permissions |

### Other

| Method | Path | Summary |
|---|---|---|
| GET | `/api/health` | Health |
| GET | `/api/meta` | Meta |

### Platform administration

| Method | Path | Summary |
|---|---|---|
| GET | `/api/admin/customers` | Customers |
| GET | `/api/admin/customers/{org_id}/invoices` | Customer Invoices |
| POST | `/api/admin/customers/{org_id}/invoices` | Record Invoice |
| PUT | `/api/admin/customers/{org_id}/subscription` | Set Subscription |
| POST | `/api/admin/invoices/{invoice_id}/paid` | Mark Paid |
| GET | `/api/admin/overview` | Overview |
| GET | `/api/admin/plans` | All Plans |
| PUT | `/api/admin/plans/{code}` | Update Plan |

### Registration

| Method | Path | Summary |
|---|---|---|
| DELETE | `/api/activities/{activity_id}` | Delete Activity |
| PUT | `/api/activities/{activity_id}` | Update Activity |
| PATCH | `/api/applications/{app_id}/answers` | Save Answers |
| PUT | `/api/applications/{app_id}/approval-rule` | Set Approval Rule |
| POST | `/api/applications/{app_id}/approvals` | Record Approval |
| POST | `/api/applications/{app_id}/drafts` | Make Draft |
| POST | `/api/applications/{app_id}/outcome` | Record Outcome |
| GET | `/api/applications/{app_id}/pack` | Download Pack |
| POST | `/api/applications/{app_id}/refresh` | Refresh From Records |
| POST | `/api/applications/{app_id}/request-approval` | Request Approval |
| POST | `/api/applications/{app_id}/submission` | Record Submission |
| GET | `/api/churches/{org_id}/activities` | List Activities |
| POST | `/api/churches/{org_id}/activities` | Add Activity |
| POST | `/api/churches/{org_id}/applications` | Start Application |
| GET | `/api/churches/{org_id}/applications/current` | Current Application |
| GET | `/api/churches/{org_id}/declarations` | Declarations Summary |
| POST | `/api/churches/{org_id}/trustees/{trustee_id}/invite` | Invite Trustee |
| GET | `/api/declarations/templates` | Declaration Templates |
| GET | `/api/me/trustee-tasks` | My Trustee Tasks |
| PATCH | `/api/narrative-drafts/{draft_id}` | Edit Draft |
| POST | `/api/narrative-drafts/{draft_id}/approve` | Approve Draft |
| POST | `/api/trustees/{trustee_id}/confirm` | Confirm My Details |
| POST | `/api/trustees/{trustee_id}/declarations` | Make Declaration |

### Regulatory assistant

| Method | Path | Summary |
|---|---|---|
| POST | `/api/assistant/ask` | Ask |
| GET | `/api/assistant/usage` | Usage |
| GET | `/api/churches/{church_id}/regulatory-flags` | Church Flags |
| POST | `/api/churches/{church_id}/regulatory-flags/{flag_id}/reviewed` | Review Flag |
| POST | `/api/regulatory/check-all` | Check All |
| POST | `/api/regulatory/entries/{chunk_id}/retire` | Retire Entry |
| POST | `/api/regulatory/entries/{chunk_id}/revise` | Revise Entry |
| GET | `/api/regulatory/sources` | List Sources |
| GET | `/api/regulatory/sources/{source_id}` | Get Source |
| POST | `/api/regulatory/sources/{source_id}/check` | Check Now |
| POST | `/api/regulatory/sources/{source_id}/entries` | Add Entry |
| POST | `/api/regulatory/sources/{source_id}/reviewed` | Mark Source Reviewed |
| GET | `/api/regulatory/updates` | List Updates |
| POST | `/api/regulatory/updates` | Record Update |
| PATCH | `/api/regulatory/updates/{update_id}` | Review Update |
| POST | `/api/regulatory/updates/{update_id}/notify-churches` | Notify |

### Regulatory rules

| Method | Path | Summary |
|---|---|---|
| GET | `/api/rules` | List Rule Sets |
| POST | `/api/rules/proposals` | Propose |
| POST | `/api/rules/{rule_set_id}/approve` | Approve |

### Support

| Method | Path | Summary |
|---|---|---|
| GET | `/api/support/categories` | Categories |
| GET | `/api/support/summary` | Summary |
| GET | `/api/support/tickets` | List Tickets |
| POST | `/api/support/tickets` | Create Ticket |
| GET | `/api/support/tickets/{ticket_id}` | Get Ticket |
| PATCH | `/api/support/tickets/{ticket_id}` | Update Ticket |
| POST | `/api/support/tickets/{ticket_id}/messages` | Add Message |
