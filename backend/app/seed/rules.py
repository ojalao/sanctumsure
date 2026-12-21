"""Initial regulatory rule sets (England and Wales).

Sources checked 21 December 2026 on GOV.UK and legislation.gov.uk. Every
rule carries its citation and classification. Seeded rule sets are inserted
as ``active`` with a system approval record so that a fresh install works;
production go-live requires a regulatory administrator to review and
re-approve them (see docs/05-regulatory-rules.md).
"""
from datetime import date

CA2011_S30 = ("Charities Act 2011, section 30 (charities not required to be registered)",
              "https://www.legislation.gov.uk/ukpga/2011/25/section/30")
SI_2021_55 = ("Charities (Exception from Registration) (Amendment) Regulations 2021 (SI 2021/55)",
              "https://www.legislation.gov.uk/uksi/2021/55")
EXCEPTED = ("Charity Commission guidance: Excepted charities",
            "https://www.gov.uk/government/publications/excepted-charities/excepted-charities--2")
CC30 = ("Charity Commission guidance: Finding and appointing new trustees (CC30), on minimum numbers set by the governing document",
        "https://www.gov.uk/government/publications/finding-new-trustees-cc30/finding-new-trustees")
CC21B = ("Charity Commission guidance: How to register a charity (CC21b)",
         "https://www.gov.uk/how-to-register-your-charity-cc21b")
CA2011_S1 = ("Charities Act 2011, sections 1 to 4 (meaning of charity and charitable purposes)",
             "https://www.legislation.gov.uk/ukpga/2011/25/part/1")
AT_A_GLANCE = ("Charity Commission: Threshold changes at a glance",
               "https://www.gov.uk/government/publications/charity-accounts/threshold-changes-at-a-glance")
RULES_UNINC = ("Charity accounts rules for trusts and unincorporated associations",
               "https://www.gov.uk/government/publications/charity-accounts/charity-accounts-rules-for-trusts-and-unincorporated-associations")
RULES_CIO = ("Charity accounts rules for charitable incorporated organisations (CIOs)",
             "https://www.gov.uk/government/publications/charity-accounts/charity-accounts-rules-for-charitable-incorporated-organisations-cios")
RULES_CO = ("Charity accounts rules for charitable companies",
            "https://www.gov.uk/government/publications/charity-accounts/charity-accounts-rules-for-charitable-companies")
SCOT = ("OSCR (Scotland) and Charity Commission for Northern Ireland",
        "https://www.gov.uk/guidance/charity-regulators-in-the-uk")

LEGAL = "legal_requirement"
GUIDANCE = "commission_guidance"
OPTION = "platform_option"


def r(key, value, description, classification, citation, note=None):
    return {"key": key, "value": value, "description": description, "classification": classification,
            "citation_title": citation[0], "citation_url": citation[1], "verification_note": note}


EXCEPTED_BODIES = [
    {"key": "grace_baptist_east_anglia", "name": "Association of Grace Baptist Churches East Anglia", "family": "baptist"},
    {"key": "grace_baptist_south_east", "name": "Association of Grace Baptist Churches South East", "family": "baptist"},
    {"key": "grace_baptist_west_anglia", "name": "Association of Grace Baptist Churches West Anglia", "family": "baptist"},
    {"key": "baptist_union_gb", "name": "Baptist Union of Great Britain", "family": "baptist"},
    {"key": "baptist_union_wales", "name": "Baptist Union of Wales", "family": "baptist"},
    {"key": "gospel_standard_trust", "name": "Gospel Standard Trust", "family": "baptist"},
    {"key": "grace_baptist_trust_corp", "name": "Grace Baptist Trust Corporation", "family": "baptist"},
    {"key": "old_baptist_union", "name": "Old Baptist Union", "family": "baptist"},
    {"key": "church_in_wales", "name": "Church in Wales", "family": "anglican"},
    {"key": "church_of_england", "name": "Church of England", "family": "anglican"},
    {"key": "congregational_federation", "name": "Congregational Federation", "family": "congregational"},
    {"key": "efcc", "name": "Evangelical Fellowship of Congregational Churches", "family": "congregational"},
    {"key": "fiec", "name": "Fellowship of Independent Evangelical Churches", "family": "evangelical"},
    {"key": "unitarian_free_christian", "name": "General Assembly of Unitarian and Free Christian Churches", "family": "unitarian"},
    {"key": "methodist_church", "name": "Methodist Church", "family": "methodist"},
    {"key": "presbyterian_church_wales", "name": "Calvinistic Methodist or Presbyterian Church in Wales", "family": "presbyterian"},
    {"key": "quakers", "name": "Religious Society of Friends", "family": "quaker"},
    {"key": "union_welsh_independents", "name": "Union of Welsh Independents", "family": "congregational"},
    {"key": "urc", "name": "United Reformed Church", "family": "reformed"},
]

FORMERLY_EXCEPTED = [
    {"key": "church_of_the_nazarene", "name": "the Church of the Nazarene"},
    {"key": "free_church_of_england", "name": "the Free Church of England"},
    {"key": "independent_methodists", "name": "the Independent Methodists"},
    {"key": "wesleyan_reformed_union", "name": "the Wesleyan Reformed Union"},
    {"key": "churches_of_christ", "name": "the Churches of Christ"},
]

CONNECTION_CONDITIONS = [
    {"key": "public_worship", "label": "The church is for public religious worship", "applies_to_bodies": None},
    {"key": "trust_corporation_trustee", "label": "A trust corporation connected with the body is a trustee",
     "applies_to_bodies": None},
    {"key": "accounts_to_methodist_body",
     "label": "The church sends its annual accounts to the Methodist Conference, a Methodist Synod or a similar body",
     "applies_to_bodies": ["methodist_church"]},
]

REGISTRATION_V1 = {
    "key": "registration.england_wales", "version": 1, "jurisdiction": "england_wales",
    "title": "Charity registration requirements, England and Wales",
    "effective_from": date(2021, 3, 31), "effective_to": None,
    "change_summary": "Initial rule set: Charities Act 2011 s.30; church exception extended to 31 March 2031 by SI 2021/55.",
    "rules": [
        r("jurisdiction", ["england", "wales"], "The Charity Commission for England and Wales registers charities based in England and Wales.", LEGAL, SCOT),
        r("charity_definition", True, "Only organisations established for exclusively charitable purposes for the public benefit are charities.", LEGAL, CA2011_S1),
        r("separate_charity_test", True, "A church that is part of another charity is the responsibility of that charity; a separate charity registers in its own right.", GUIDANCE, CC21B,
          "Whether a congregation is a separate charity can be complex; professional review recommended."),
        r("general_registration_income_threshold", 5000, "Charities with gross income of £5,000 or less are not required to register (s.30(2)(d)).", LEGAL, CA2011_S30),
        r("excepted_income_limit", 100000, "Excepted charities with gross income of £100,000 or less are not required to register (s.30(2)(b)-(c)).", LEGAL, CA2011_S30),
        r("church_exception_end_date", "2031-03-31", "The exception from registration for qualifying church charities ends on 31 March 2031.", LEGAL, SI_2021_55),
        r("excepted_church_bodies", EXCEPTED_BODIES, "Bodies a church charity must be connected with to be excepted (Charities (Exception from Registration) Regulations 1996, Schedule 2, as amended).", LEGAL, EXCEPTED,
          "List taken from Commission guidance, which introduces some entries with 'including'. Verify against Schedule 2 before go-live."),
        r("excepted_church_connection_conditions", CONNECTION_CONDITIONS, "A qualifying church must also meet one of these conditions.", LEGAL, EXCEPTED),
        r("formerly_excepted_bodies", FORMERLY_EXCEPTED, "Churches of these bodies are no longer excepted under the 1996 regulations.", GUIDANCE, EXCEPTED),
        r("excepted_voluntary_registration", True, "An excepted charity with income of £100,000 or less must be registered if it asks (s.30(3)).", LEGAL, CA2011_S30),
        r("small_charity_voluntary_registration", "exceptional_circumstances", "Small non-CIO charities under £5,000 may apply, but the Commission only considers this in exceptional circumstances.", GUIDANCE, CC21B),
        r("cio_must_register", True, "A CIO must register whatever its income; it only exists once registered.", LEGAL, CC21B),
        r("governing_document_required", True, "A registration application must include the charity's governing document.", GUIDANCE, CC21B),
        r("recommended_minimum_trustees", 3, "Having at least three trustees is widely recommended good practice; it is not a legal or Charity Commission requirement. Check the governing document, which may set a minimum.", "good_practice", CC30,
          "Good practice recommendation, not a legal requirement for unincorporated charities."),
    ],
}


def _accounts(key, title, version, eff_from, eff_to, cite, *, old, cio=False, company=False):
    ie, rp, qual, audit_inc, audit_assets_inc, audit_assets = (
        (25000, 250000, 250000, 1000000, 250000, 3260000) if old else (40000, 500000, 500000, 1500000, 500000, 5000000))
    rules = [
        r("filing_deadline_months", 10, "Annual return, accounts and TAR are due within 10 months of the financial year end.", LEGAL, AT_A_GLANCE),
        r("annual_return_income_over", 10000, "Registered charities with income over £10,000 must submit an annual return.", LEGAL, AT_A_GLANCE),
        r("tar_accounts_submission_income_over", 25000, "Registered charities with income over £25,000 must send accounts and a trustees' annual report.", LEGAL, AT_A_GLANCE),
        r("independent_examination_income_over", ie, f"Independent examination (or audit) is required if income is over £{ie:,}.", LEGAL, AT_A_GLANCE),
        r("receipts_payments_max_income", rp, f"Receipts and payments accounts are allowed up to £{rp:,} income (not for companies).", LEGAL, AT_A_GLANCE),
        r("qualified_examiner_income_over", qual, f"Above £{qual:,} an independent examiner must be professionally qualified.", LEGAL, AT_A_GLANCE),
        r("audit_income_over", audit_inc, f"Audit is required if income is over £{audit_inc:,}.", LEGAL, AT_A_GLANCE),
        r("audit_assets_income_over", audit_assets_inc, f"Audit is required if income is over £{audit_assets_inc:,} and gross assets are over the asset threshold.", LEGAL, AT_A_GLANCE),
        r("audit_assets_over", audit_assets, f"Gross assets threshold for the audit test: £{audit_assets:,}.", LEGAL, AT_A_GLANCE),
    ]
    if cio:
        rules += [r("annual_return_all_registered", True, "All CIOs must submit information yearly whatever their income.", LEGAL, cite),
                  r("tar_submission_all_registered", True, "All CIOs must prepare and send accounts and a trustees' annual report.", LEGAL, cite)]
    if company:
        rules += [r("accruals_always", True, "Charitable companies must always prepare accruals accounts.", LEGAL, cite)]
    return {"key": key, "version": version, "jurisdiction": "england_wales", "title": title,
            "effective_from": eff_from, "effective_to": eff_to,
            "change_summary": "Thresholds before 30 September 2026." if old else
            "New thresholds for financial years ending on or after 30 September 2026.",
            "rules": rules}


OLD_TO = date(2026, 9, 29)
NEW_FROM = date(2026, 9, 30)
EPOCH = date(2015, 1, 1)

ACCOUNT_SETS = []
for key, title, cite, kw in [
    ("accounts.england_wales.unincorporated", "Accounts and reporting: trusts and unincorporated associations", RULES_UNINC, {}),
    ("accounts.england_wales.cio", "Accounts and reporting: CIOs", RULES_CIO, {"cio": True}),
    ("accounts.england_wales.charitable_company", "Accounts and reporting: charitable companies", RULES_CO, {"company": True}),
]:
    ACCOUNT_SETS.append(_accounts(key, title, 1, EPOCH, OLD_TO, cite, old=True, **kw))
    ACCOUNT_SETS.append(_accounts(key, title, 2, NEW_FROM, None, cite, old=False, **kw))

REMINDERS_V1 = {
    "key": "reminders.default", "version": 1, "jurisdiction": "england_wales",
    "title": "Default reminder schedule", "effective_from": EPOCH, "effective_to": None,
    "change_summary": "Reminders 90, 60, 30, 14 days before, on the day, and 7 days after.",
    "rules": [r("offsets_days", [90, 60, 30, 14, 0, -7], "Days before (positive) or after (negative) a deadline to remind.", OPTION,
                ("SanctumSure product specification", "https://www.gov.uk/government/publications/charity-accounts"))],
}

SERIOUS_INCIDENTS = ("Charity Commission guidance: How to report a serious incident in your charity",
                     "https://www.gov.uk/guidance/how-to-report-a-serious-incident-in-your-charity")
PREPARE_RETURN = ("Charity Commission guidance: Prepare a charity annual return",
                  "https://www.gov.uk/guidance/prepare-a-charity-annual-return")

# Checked 21 December 2026. The annual return asks for a serious incident declaration from
# charities with income over £25,000 (CIOs included on the same income test).
ANNUAL_RETURN_V1 = {
    "key": "annual_return.england_wales", "version": 1, "jurisdiction": "england_wales",
    "title": "Annual return content", "effective_from": EPOCH, "effective_to": None,
    "change_summary": "Serious incident declaration and document upload rules for the annual return.",
    "rules": [
        r("serious_incident_declaration_income_over", 25000,
          "Charities with income over £25,000 must declare in the annual return that there were no serious incidents in the "
          "year that should have been reported but were not.", GUIDANCE, SERIOUS_INCIDENTS),
        r("examiner_report_with_accounts", True,
          "Where accounts must be independently examined or audited, the examiner's or auditor's report is uploaded with them.",
          GUIDANCE, PREPARE_RETURN),
    ],
}

# Mostly platform defaults (not legal requirements); the safeguarding policy cycle is Commission
# guidance. A church can shorten its own review cycle for other policies.
GOVERNANCE_V1 = {
    "key": "governance.review_cycles", "version": 1, "jurisdiction": "england_wales",
    "title": "Governance review cycles (platform defaults)", "effective_from": EPOCH, "effective_to": None,
    "change_summary": "Default review cycles for policies, insurance and safeguarding training reminders.",
    "rules": [
        r("policy_review_months", 12, "Suggested review cycle for other church policies. Good practice, not a legal requirement; "
          "check the governing document and any denominational requirements.", OPTION,
          ("SanctumSure product default", "https://www.gov.uk/guidance/safeguarding-duties-for-charity-trustees")),
        r("safeguarding_policy_review_months", 12, "Safeguarding policies should be reviewed as necessary, always after a serious "
          "incident and at least once a year.", GUIDANCE,
          ("Charity Commission guidance: Safeguarding and protecting people for charities and trustees",
           "https://www.gov.uk/guidance/safeguarding-duties-for-charity-trustees")),
        r("safeguarding_training_refresh_months", 36, "Flag when the safeguarding lead's recorded training is older than this. "
          "Platform default; follow your denomination's or training provider's refresher period.", OPTION,
          ("SanctumSure product default", "https://www.gov.uk/guidance/safeguarding-duties-for-charity-trustees")),
        r("review_reminder_offsets_days", [60, 30, 0, -14], "Reminders before (positive) and after (negative) a policy "
          "review date or insurance expiry.", OPTION, ("SanctumSure product default", "https://www.gov.uk/guidance/safeguarding-duties-for-charity-trustees")),
    ],
}

ALL_RULE_SETS = [REGISTRATION_V1, *ACCOUNT_SETS, REMINDERS_V1, ANNUAL_RETURN_V1, GOVERNANCE_V1]
