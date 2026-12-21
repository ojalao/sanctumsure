# Regulatory rules

All legal numbers and lists live in `regulatory_rule_sets` / `regulatory_rules`, seeded from
`backend/app/seed/rules.py`. Engines read only **active, approved** rule sets whose effective window
covers the relevant date (assessment date for registration; financial year end for accounts).

Sources checked 21 December 2026.

## Rule sets

| Key | Versions | Effective by |
|---|---|---|
| `registration.england_wales` | v1 from 31 Mar 2021 | assessment date |
| `accounts.england_wales.unincorporated` | v1 (FYE to 29 Sep 2026), v2 (FYE from 30 Sep 2026) | financial year end |
| `accounts.england_wales.cio` | v1, v2 (+ annual return and TAR for all CIOs) | financial year end |
| `accounts.england_wales.charitable_company` | v1, v2 (+ accruals always) | financial year end |
| `reminders.default` | v1: 90, 60, 30, 14, 0 days before; 7 after | — |

## Key values

| Rule | Value | Classification | Source |
|---|---|---|---|
| General registration threshold | £5,000 | Legal | Charities Act 2011 s.30(2)(d) |
| Excepted charity income limit | £100,000 | Legal | s.30(2)(b)-(c) |
| Church exception end | 31 March 2031 | Legal | SI 2021/55 |
| Listed bodies | 19 bodies (Baptist, Anglican, Congregational, FIEC, Unitarian, Methodist, Presbyterian Church of Wales, Quakers, Union of Welsh Independents, URC) | Legal | Excepted charities guidance |
| Connection conditions | public worship; connected trust corporation as trustee; accounts to Methodist Conference/Synod (Methodist only) | Legal | Excepted charities guidance |
| No longer excepted | Church of the Nazarene, Free Church of England, Independent Methodists, Wesleyan Reformed Union, Churches of Christ | Guidance | Excepted charities guidance |
| CIO must register | always | Legal | CC21b |
| Annual return | income > £10,000 (all CIOs) | Legal | Threshold changes at a glance |
| Accounts + TAR to Commission | income > £25,000 (all CIOs) | Legal | same |
| Independent examination | > £25,000 (old) / > £40,000 (new) | Legal | same |
| Receipts and payments allowed | ≤ £250,000 / ≤ £500,000 (not companies) | Legal | same |
| Qualified examiner | > £250,000 / > £500,000 | Legal | same |
| Audit | > £1m or > £250k with assets > £3.26m (old); > £1.5m or > £500k with assets > £5m (new) | Legal | same |
| Filing deadline | 10 months after FYE | Legal | same |

## Registration application (Phase 3), checked against GOV.UK on 21 December 2026

Source: [How to register your charity (CC21b)](https://www.gov.uk/guidance/how-to-register-your-charity-cc21b) and [automatic disqualification rules](https://www.gov.uk/guidance/automatic-disqualification-rules-for-charity-trustees-and-charity-senior-positions).

| What the Commission asks for | How SanctumSure handles it | Classification |
|---|---|---|
| Governing document, as a PDF | Verified constitution or trust deed must be on file; included in the pack | Commission requirement |
| Proof of income over £5,000 (not CIOs): latest accounts, recent bank statement or funding offer | Blocking check unless a verified accounts document exists | Commission requirement |
| Each trustee's full name, previous names, date of birth, address and postcode, contact details | Trustee confirms their own; blocking until confirmed | Commission requirement |
| Bank details (sort code and account number) | Asked as yes/no plus bank name only; numbers are never stored | Commission requirement |
| Statement on payments or benefits to trustees and connected people | Section G question; blocking until answered | Commission requirement |
| Trustee declaration form, signed by hand ("cannot accept electronic signatures") | In-app declarations are internal readiness only; the pack says the Commission's form must be signed by hand | Commission requirement |
| Declaration that legally required checks were done, if working with children or adults at risk | Section G question; blocking unless confirmed | Commission requirement (the checks themselves are legal duties) |
| Minimum number of trustees | CC21b does not state one; SanctumSure warns below 3 as good practice only | Good practice |
| Charitable purposes and public benefit | Drafted only from recorded evidence; flagged if objects do not mention religion | Commission guidance |

False or misleading information to the Commission is an offence under section 60 of the Charities Act 2011; the declaration text says so.

## Annual compliance rules (Phase 5, checked 21 December 2026)

| Rule set | Rule | Value | Kind | Source |
|---|---|---|---|---|
| `annual_return.england_wales` v1 | Serious incident declaration in the annual return | income over £25,000 | Commission requirement | [How to report a serious incident](https://www.gov.uk/guidance/how-to-report-a-serious-incident-in-your-charity) |
| `annual_return.england_wales` v1 | Examiner's or auditor's report uploaded with the accounts | when accounts are sent and must be examined or audited | Commission requirement | [Prepare a charity annual return](https://www.gov.uk/guidance/prepare-a-charity-annual-return) |
| `governance.review_cycles` v1 | Safeguarding policy review | at least every 12 months, and after a serious incident | Commission guidance | [Safeguarding and protecting people](https://www.gov.uk/guidance/safeguarding-duties-for-charity-trustees) |
| `governance.review_cycles` v1 | Other policy reviews | 12 months (church can shorten) | SanctumSure default | — |
| `governance.review_cycles` v1 | Safeguarding training flag | older than 36 months | SanctumSure default; follow your denomination | — |
| `governance.review_cycles` v1 | Review and expiry reminders | 60 and 30 days before, on the day, 14 days after | SanctumSure default | — |

Filing deadlines, the annual return and accounts thresholds come from the existing `accounts.*` rule sets. Serious incident categories follow the Commission's guidance. SanctumSure never decides whether an incident must be reported; the trustees record their decision. Policy types say whether a written policy is a legal requirement (health and safety with five or more employees, per [HSE](https://www.hse.gov.uk/simple-health-safety/policy/index.htm); data protection under UK GDPR), Commission guidance (safeguarding) or good practice (the rest).

## Regulatory knowledge base and monitoring (Phase 6, checked 21 December 2026)

The assistant answers only from two things: knowledge entries (SanctumSure's short summaries of
official sources, each linked to its source) and the active rule sets on this page. It does not use
general AI knowledge. Entries and rules are kept apart on purpose: entries explain, rules drive the
engines, and neither changes the other.

| Source | Publisher | How it is checked | Entries |
|---|---|---|---|
| [Charities Act 2011, section 30](https://www.legislation.gov.uk/ukpga/2011/25/section/30) | legislation.gov.uk | By hand | 3 (registration rule, voluntary registration under s30(3), CIOs excluded from ss30–34) |
| [SI 2021/55](https://www.legislation.gov.uk/uksi/2021/55) | legislation.gov.uk | By hand | 1 (church exception to 31 March 2031) |
| [Excepted charities](https://www.gov.uk/government/publications/excepted-charities/excepted-charities--2) | Charity Commission | GOV.UK Content API | 2 |
| [CC21b How to register](https://www.gov.uk/guidance/how-to-register-your-charity-cc21b) | Charity Commission | GOV.UK Content API | 4 (one is labelled good practice: three trustees) |
| [Prepare a charity annual return](https://www.gov.uk/guidance/prepare-a-charity-annual-return) | Charity Commission | GOV.UK Content API | 4 |
| [Threshold changes at a glance](https://www.gov.uk/government/publications/charity-accounts/threshold-changes-at-a-glance) | Charity Commission | GOV.UK Content API | 2 |
| [Serious incidents](https://www.gov.uk/guidance/how-to-report-a-serious-incident-in-your-charity) | Charity Commission | GOV.UK Content API | 1 |
| [Safeguarding duties](https://www.gov.uk/guidance/safeguarding-duties-for-charity-trustees) | Charity Commission | GOV.UK Content API | 1 |
| [CC3 The essential trustee](https://www.gov.uk/government/publications/the-essential-trustee-what-you-need-to-know-cc3/the-essential-trustee-what-you-need-to-know-what-you-need-to-do) | Charity Commission | GOV.UK Content API | 1 (six duties) |
| [PB1 Public benefit](https://www.gov.uk/government/publications/public-benefit-the-public-benefit-requirement-pb1) | Charity Commission | GOV.UK Content API | 1 |
| [CC29 Conflicts of interest](https://www.gov.uk/government/publications/conflicts-of-interest-a-guide-for-charity-trustees-cc29) | Charity Commission | GOV.UK Content API | 1 |
| [ICO special category conditions](https://ico.org.uk/for-organisations/uk-gdpr-guidance-and-resources/lawful-basis/special-category-data/what-are-the-conditions-for-processing/) | ICO | By hand | 2 (religion is special category data; limits of Article 9(2)(d)) |

How a change is handled:

1. The monitor fetches each GOV.UK page's content through `https://www.gov.uk/api/content/<path>`, keeps a snapshot, and compares a hash of the text. A difference creates a regulatory update with the publisher's date, its latest change note (only if newer than our last snapshot), a text diff, the affected areas and rules, and how many churches could be affected.
2. Until a person has confirmed the summaries still match, the assistant warns anyone whose answer cites that source.
3. A regulatory administrator writes a plain-English explanation and either dismisses the update or marks it reviewed. Only reviewed updates can go to churches, and once sent they are locked.
4. If a threshold or list must change, the administrator proposes a new rule-set version linked to the update. It has no effect until a different regulatory administrator approves it.
5. Corrections to a knowledge entry create a new version; the old wording stays in the history.

## Items needing verification before go-live

1. Exact Schedule 2 list of the 1996 Regulations (guidance introduces some entries with "including").
2. Whether the church exception can apply to a charitable company (engine returns "further assessment").
3. Charitable company audit interaction with the Companies Act 2006 (Companies House deadlines not modelled).
4. Wording of voluntary registration for charities under £5,000 (Commission: "exceptional circumstances").
5. Whether a trustees' annual report is required from an excepted (unregistered) church; SanctumSure presents it as good practice only.
6. The trustees' report headings are suggestions; check them against the Commission's reporting guidance (CC15d) for each size of charity.
7. The 23 knowledge entries in `backend/app/seed/knowledge.py` should each be read against the official page by a regulatory administrator before go-live. The CC29 entry describes what the guide covers rather than its detail; the PB1 entry summarises the landing page only (the full guidance is a PDF).

## Changing a rule

1. A regulatory administrator proposes a new version (`POST /api/rules/proposals`) with citations.
2. A **different** regulatory administrator approves it (`POST /api/rules/{id}/approve`); the database also rejects approver = proposer.
3. Past assessments keep the rule-set version they used (`registration_assessments.rule_set_versions`).
