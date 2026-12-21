# Data protection pack (draft for sign-off)

**Status: draft.** This sets out how SanctumSure handles personal data, so that the business's data protection adviser can check it, complete it and sign it off. It is not legal advice. Wherever it says *to confirm*, someone qualified must decide before launch.

## 1. Roles

| Who | Role under UK GDPR | For what |
|---|---|---|
| Each church (or the denomination, where it runs the account for its churches) | **Controller** | Its own records: trustees, people invited as users, documents, finances, governance and compliance records |
| SanctumSure (the business) | **Processor** for the above | Hosting and processing on the church's instructions, under a data processing agreement (Article 28) |
| SanctumSure | **Controller** | Its own customer relationship: account holders' sign-in details, billing contacts, support requests, security logs, and platform analytics (totals only) |

*To confirm:* whether a denomination that manages its churches' records is a joint controller with each church, or a processor for them. The answer depends on the denomination's own rules and agreements.

## 2. Records of processing (summary)

| Purpose | Data | People | Lawful basis (Art. 6) | Special category / criminal (Art. 9 / 10) | Retention (proposed) |
|---|---|---|---|---|---|
| Accounts and sign-in | Name, email, password hash, encrypted MFA secret, login history, IP address | Users | SanctumSure: contract (6(1)(b)); security logging: legitimate interests (6(1)(f)) | None on its own. *Note:* holding a role in a named church can reveal religious belief, see below | Account: life of the subscription plus 12 months. Login history: 12 months |
| Church registration and compliance records | Church details, trustee names, roles, contact details, home address, date of birth, appointment dates, declarations, meeting records, financial figures | Trustees, officers, named contacts | Church (controller): legal obligation (6(1)(c)) for what the Charities Act 2011 and Commission requirements need; legitimate interests (6(1)(f)) for internal governance records | **Religious belief** (trustees of a church). Church's likely condition: **9(2)(d)** not-for-profit body with a religious aim, *but only* for members, former members or regular contacts, and only if not disclosed outside the body without consent. Disclosure to the Charity Commission or a denomination needs another condition. *To confirm:* candidates include Schedule 1 Part 2 of the DPA 2018 (for example paragraph 6, statutory purposes), or explicit consent. **Declarations** can include criminal-offence data (disqualification): Article 10 with a Schedule 1 condition, *to confirm* | While the church is a customer, plus 6 years after the record stops being current (matching charity record-keeping practice). *To confirm* with each church |
| Documents uploaded | Whatever the document contains (constitutions, accounts, minutes, policies) | As above | As above | As above. Safeguarding case details are **not** wanted: the app asks churches not to upload them and refuses personal details in safeguarding oversight | As the church sets. Default: as for church records |
| AI document reading and assistant (optional) | Document text with identifiers removed; questions with identifiers removed | As above | Church: legitimate interests (efficiency), opt-in per church | Redaction reduces, but may not remove, special category data. *To confirm:* include in the DPIA | Provider: none beyond its terms (no training on customer content). SanctumSure: counts only, no content |
| Denomination oversight | Church status, progress and missing documents. No trustee personal data in exports | Church officers named as contacts | Denomination: legitimate interests, or its own constitution | Affiliation is religious-belief data about the church's people. *To confirm* (see 9(2)(d) limits above) | While the affiliation lasts |
| Billing | Billing contact, plan, invoices, Stripe customer id (no card details) | Account holders | SanctumSure: contract; legal obligation for accounting records | None | 6 years after the financial year (HMRC record-keeping) |
| Support | Request text and replies | Users | SanctumSure: contract / legitimate interests | Users are asked not to include personal or safeguarding details | 2 years after the request closes |
| Audit log | Who changed what and when. Sensitive values (dates of birth, addresses, secrets, declaration answers) are redacted | Users | Legitimate interests (accountability, security) | Minimised by redaction | Life of the church record (it evidences approvals) |

## 3. Article 9(2)(d): why it isn't enough on its own

The not-for-profit condition only covers a body with a religious aim processing data about its **members, former members, or people in regular contact with it for its purposes**, and **only if the data is not disclosed outside the body without consent**. So:

- A church can rely on it for its internal trustee and governance records.
- It does **not** cover sending trustee details to the Charity Commission, or sharing them with a denomination (if that is a separate body), and SanctumSure cannot rely on it as the basis for everything.
- Each disclosure purpose needs its own condition, documented in the church's records. SanctumSure supports this by keeping disclosures explicit:
  - the application pack is downloaded by a person with permission, and the download is audited;
  - denomination exports contain no trustee personal data.

## 4. Privacy by design in the product

- Data minimisation:
  - bank account numbers are never collected;
  - trustee dates of birth and home addresses are visible only to roles with "view private trustee data", and never appear in reports, exports or the audit log;
  - safeguarding oversight refuses emails, phone numbers and dates of birth.
- Tenant isolation is enforced by the database (row-level security), as well as by the app.
- Encryption:
  - TLS in transit;
  - documents encrypted at rest (AES-256-GCM, or SSE-KMS on S3);
  - MFA secrets encrypted in the database;
  - backups encrypted with age.
- Download links are signed, bound to one user and expire after 5 minutes.
- AI is off unless both the platform and the church switch it on; identifiers are redacted before sending; the AI never changes records without a person confirming.
- People with administrative roles must use two-step verification.
- Demonstration data is flagged and kept apart from real customer data.

## 5. Data subjects' rights: current procedure

| Right | How it's handled now | Product follow-up |
|---|---|---|
| Access (SAR) | The church (controller) receives the request. Its administrator can see and export the person's trustee record, documents and approvals. SanctumSure support helps the controller on request, and can extract login history and audit entries by database query, recorded as a support ticket | Self-service "export a person's data" for church administrators |
| Rectification | Church administrators edit records; trustees can correct and confirm their own details in the trustee portal | — |
| Erasure | Church administrators can mark trustees as resigned and archive documents. Permanent deletion of a single person's data, and full deletion of a church's data at the end of a contract is a support procedure, followed by backup expiry | Automated retention and deletion jobs using the periods above |
| Restriction and objection | Handled by the controller with support's help | — |
| Portability | Application pack (structured JSON and files) and register exports | — |

Respond within one month, extendable by two further months for complex requests.

## 6. Processors and subprocessors (SanctumSure's list)

| Subprocessor | Purpose | Location | Status |
|---|---|---|---|
| Hosting and database provider | Running the platform | UK region required | *To choose* |
| Object storage / KMS | Documents | UK region | *To choose* (usually the same provider) |
| Email provider | Invitations, reminders, password resets | UK/EU | *To choose* |
| Stripe | Card payments (card data never reaches SanctumSure) | International, under Stripe's data processing agreement | Optional, configured by the business |
| Anthropic | AI reading and answers (optional, opt-in per church) | International. *To confirm:* transfer mechanism (UK IDTA or addendum) and data processing agreement | Off by default |

Keep this list on the website, and tell customers before adding a subprocessor.

## 7. DPIA outline

A DPIA is needed: the platform processes special category data (religious belief, and possibly criminal-offence data) at scale, and uses AI. Outline:

1. **Description.** Purposes and data flows (sections 1 and 2), and the architecture (`docs/01-architecture.md`).
2. **Necessity and proportionality.** Registration is a legal duty for many churches (the church exception ends 31 March 2031); the data collected follows the Commission's registration questions. Minimisation is described in section 4.
3. **Risks:**
   - cross-church disclosure;
   - a breach of trustee home addresses or dates of birth;
   - AI provider access to special category data;
   - denomination over-reach;
   - inaccurate AI extraction leading to wrong filings;
   - excessive retention.
4. **Measures.** Row-level security plus the security sweep tests; field restrictions; redaction and opt-in AI; human confirmation of every extracted value; insert-only approvals and audit; retention periods; MFA; encrypted backups; a penetration test before launch.
5. **Residual risk and sign-off.** By the DPO or adviser; consult the ICO if high risk remains.

## 8. Breach handling

See section 8 of `docs/06-deployment-and-operations.md`:

- SanctumSure, as processor, tells the controller without undue delay;
- the controller decides on reporting to the ICO (within 72 hours where required) and on telling the people affected;
- SanctumSure, as controller of its own data, reports its own breaches directly.

## 9. Privacy notice points

The website and sign-up page need a privacy notice covering:

- SanctumSure's identity and contact details;
- the purposes and bases in section 2 where SanctumSure is controller;
- the processor role for church data;
- subprocessors and international transfers;
- retention;
- rights;
- the right to complain to the ICO.

Churches need their own notice for trustees. A template is a sensible follow-up, clearly labelled as an example needing the church's review, in the same way as the policy templates.
