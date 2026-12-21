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

## Items needing verification before go-live

1. Exact Schedule 2 list of the 1996 Regulations (guidance introduces some entries with "including").
2. Whether the church exception can apply to a charitable company (engine returns "further assessment").
3. Charitable company audit interaction with the Companies Act 2006 (Companies House deadlines not modelled).
4. Wording of voluntary registration for charities under £5,000 (Commission: "exceptional circumstances").

## Changing a rule

1. A regulatory administrator proposes a new version (`POST /api/rules/proposals`) with citations.
2. A **different** regulatory administrator approves it (`POST /api/rules/{id}/approve`); the database also rejects approver = proposer.
3. Past assessments keep the rule-set version they used (`registration_assessments.rule_set_versions`).
