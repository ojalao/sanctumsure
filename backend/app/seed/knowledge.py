"""Initial regulatory knowledge base.

Each entry is SanctumSure's own short, plain-English summary of one point in an official
source, with a link to that source. Every point below was checked against the live source
in December 2026 (verified_on). Entries are summaries, not copies: the official page is
always the authority, and the assistant links to it.

Sources on GOV.UK are monitored through the GOV.UK Content API. legislation.gov.uk and ICO
pages are marked for manual checking until an automated check is set up for them.
"""
from datetime import date

V = date(2026, 12, 21)
LEG, GUIDE, DENOM, GOOD, OPTION = ("legal_requirement", "commission_guidance", "denominational_requirement",
                                   "good_practice", "platform_option")

SOURCES = [
    {
        "key": "charities_act_2011_s30", "publisher": "legislation_gov_uk", "monitor_method": "manual",
        "title": "Charities Act 2011, section 30 (charities not required to be registered)",
        "url": "https://www.legislation.gov.uk/ukpga/2011/25/section/30",
        "workflows": ["eligibility", "registration"], "rule_keys": ["registration.england_wales"],
        "chunks": [
            ("s30_general_rule", "Every charity must register unless it falls in an exception", LEG,
             "Section 30(1) of the Charities Act 2011 says every charity in England and Wales must be registered with "
             "the Charity Commission unless section 30(2) applies to it. Section 30(2) covers exempt charities, charities "
             "excepted by a Commission order or by regulations whose gross income is not more than £100,000 and that "
             "meet the conditions of the exception, and charities whose gross income is not more than £5,000."),
            ("s30_voluntary", "Excepted and small charities can ask to be registered", LEG,
             "Under section 30(3), a charity that does not have to register because it is excepted (income up to "
             "£100,000) or because its income is £5,000 or less must be registered if it asks to be. Exempt charities "
             "are not included in this."),
            ("s30_cio", "CIOs must always be registered", LEG,
             "Sections 30 to 34 of the Charities Act 2011 do not apply to Charitable Incorporated Organisations (CIOs). "
             "A CIO only comes into existence when it is registered, so the £5,000 and £100,000 thresholds do not apply "
             "to it."),
        ],
    },
    {
        "key": "exception_regs_2021", "publisher": "legislation_gov_uk", "monitor_method": "manual",
        "title": "Charities (Exception from Registration) (Amendment) Regulations 2021 (SI 2021/55)",
        "url": "https://www.legislation.gov.uk/uksi/2021/55",
        "workflows": ["eligibility", "registration"], "rule_keys": ["registration.england_wales"],
        "chunks": [
            ("church_exception_2031", "The church registration exception ends on 31 March 2031", LEG,
             "The 2021 amendment regulations extended the temporary exception from registration for certain church "
             "charities (those connected with listed Christian denominations and meeting the conditions) until "
             "31 March 2031. After that date, a church charity that is not otherwise exempt or below the £5,000 "
             "threshold will need to be registered."),
        ],
    },
    {
        "key": "excepted_charities_guidance", "publisher": "charity_commission", "monitor_method": "govuk_content",
        "title": "Excepted charities (Charity Commission guidance)",
        "url": "https://www.gov.uk/government/publications/excepted-charities/excepted-charities--2",
        "workflows": ["eligibility", "registration"], "rule_keys": ["registration.england_wales"],
        "chunks": [
            ("excepted_what", "What an excepted charity is", GUIDE,
             "An excepted charity is one that does not have to register with the Charity Commission while its gross "
             "income is £100,000 or less, because it falls in a class excepted by order or regulations. Being excepted "
             "is not the same as being outside charity law: excepted charities are still regulated by the Commission "
             "and their trustees still have the duties of charity trustees."),
            ("excepted_over_limit", "Excepted charities with income over £100,000 must register", GUIDE,
             "If an excepted charity's gross income goes above £100,000, it must register with the Commission. Whether "
             "a particular church qualifies for the church exception depends on its connection with a listed "
             "denomination and the conditions that apply to that denomination, not only on its income."),
        ],
    },
    {
        "key": "cc21b_register", "publisher": "charity_commission", "monitor_method": "govuk_content",
        "title": "How to register your charity (CC21b)",
        "url": "https://www.gov.uk/guidance/how-to-register-your-charity-cc21b",
        "workflows": ["registration", "trustees"], "rule_keys": ["registration.england_wales"],
        "chunks": [
            ("register_who", "Who needs to register", GUIDE,
             "A charity in England or Wales generally needs to register if its income is more than £5,000 a year, "
             "unless it is exempt or excepted. A CIO must register whatever its income."),
            ("register_how", "How registration is done", GUIDE,
             "Registration is applied for through the Charity Commission's online registration service. The "
             "application asks for the charity's governing document, details of its purposes and activities, its "
             "trustees and its finances. SanctumSure helps prepare this information but does not submit the "
             "application: an authorised person submits it through the Commission's own service."),
            ("register_trustee_declaration", "Trustee declarations for registration", GUIDE,
             "Each trustee has to confirm they are eligible to act and that the charity's information is correct. "
             "The Commission's trustee declaration has to be completed in the way the Commission asks: it does not "
             "accept electronic signatures on that form, so trustees sign it themselves. Declarations made inside "
             "SanctumSure are an internal readiness check only."),
            ("trustee_number", "Number of trustees", GOOD,
             "The Commission's guidance does not set a legal minimum number of trustees for every charity; the "
             "governing document may set one. Having at least three trustees is widely treated as good practice. "
             "SanctumSure labels this as good practice, not a legal requirement."),
        ],
    },
    {
        "key": "annual_return_guidance", "publisher": "charity_commission", "monitor_method": "govuk_content",
        "title": "Prepare a charity annual return",
        "url": "https://www.gov.uk/guidance/prepare-a-charity-annual-return",
        "workflows": ["annual_compliance"], "rule_keys": ["accounts.england_wales.unincorporated",
                                                          "accounts.england_wales.cio",
                                                          "accounts.england_wales.charitable_company",
                                                          "annual_return.england_wales"],
        "chunks": [
            ("ar_deadline", "Annual return deadline", GUIDE,
             "A registered charity's annual return must be sent within 10 months of the end of its financial year."),
            ("ar_who", "Which charities file an annual return", GUIDE,
             "Registered charities with income over £10,000 must file an annual return. All CIOs must file one "
             "whatever their income."),
            ("ar_documents", "Accounts and trustees' report with the return", GUIDE,
             "Charities with income over £25,000, and all CIOs, must also upload their trustees' annual report, "
             "accounts and, where required, the independent examiner's or auditor's report when they file."),
            ("ar_serious_incident_declaration", "Serious incident declaration in the return", GUIDE,
             "Charities with income over £25,000 must confirm in the annual return whether there were any serious "
             "incidents in the year that should have been reported to the Commission but were not."),
        ],
    },
    {
        "key": "accounts_threshold_changes", "publisher": "charity_commission", "monitor_method": "govuk_content",
        "title": "Charity accounts: threshold changes at a glance",
        "url": "https://www.gov.uk/government/publications/charity-accounts/threshold-changes-at-a-glance",
        "workflows": ["annual_compliance", "accounts"], "rule_keys": ["accounts.england_wales.unincorporated",
                                                                      "accounts.england_wales.cio",
                                                                      "accounts.england_wales.charitable_company"],
        "chunks": [
            ("thresholds_2026", "Accounts thresholds for years ending on or after 30 September 2026", LEG,
             "For financial years ending on or after 30 September 2026, the thresholds for trusts, unincorporated "
             "associations and CIOs are: independent examination normally needed when income is over £40,000; "
             "receipts and payments accounts allowed up to £500,000 income (accruals accounts above that); audit "
             "generally needed when income is over £1.5 million, or over £500,000 where gross assets are over "
             "£5 million. Earlier years use the previous thresholds."),
            ("company_accruals", "Charitable companies always prepare accruals accounts", LEG,
             "A charitable company must prepare accruals accounts whatever its income. The receipts and payments "
             "option is only for non-company charities."),
        ],
    },
    {
        "key": "serious_incident_guidance", "publisher": "charity_commission", "monitor_method": "govuk_content",
        "title": "How to report a serious incident in your charity",
        "url": "https://www.gov.uk/guidance/how-to-report-a-serious-incident-in-your-charity",
        "workflows": ["serious_incidents", "safeguarding"], "rule_keys": ["annual_return.england_wales"],
        "chunks": [
            ("si_trustees", "Trustees decide and report serious incidents promptly", GUIDE,
             "Trustees are responsible for reporting serious incidents to the Charity Commission. The Commission asks "
             "for reports to be made promptly. Its guidance gives categories and examples. SanctumSure records what "
             "the trustees decided; it never decides whether something must be reported."),
        ],
    },
    {
        "key": "safeguarding_duties", "publisher": "charity_commission", "monitor_method": "govuk_content",
        "title": "Safeguarding duties for charity trustees",
        "url": "https://www.gov.uk/guidance/safeguarding-duties-for-charity-trustees",
        "workflows": ["safeguarding", "governance"], "rule_keys": ["governance.review_cycles"],
        "chunks": [
            ("sg_review", "Review safeguarding policies at least once a year", GUIDE,
             "The Commission's guidance says trustees should review their safeguarding policies and procedures at "
             "least once a year, and make sure they are followed."),
        ],
    },
    {
        "key": "cc3_essential_trustee", "publisher": "charity_commission", "monitor_method": "govuk_content",
        "title": "The essential trustee: what you need to know, what you need to do (CC3)",
        "url": "https://www.gov.uk/government/publications/the-essential-trustee-what-you-need-to-know-cc3/"
               "the-essential-trustee-what-you-need-to-know-what-you-need-to-do",
        "workflows": ["trustees", "governance"], "rule_keys": [],
        "chunks": [
            ("cc3_duties", "The main duties of charity trustees", GUIDE,
             "CC3 sets out trustees' main duties: make sure you are eligible to be a trustee (you must not act if you "
             "are disqualified, unless the Commission has given a waiver); make sure the charity follows its "
             "governing document and the law; act in the charity's best interests; manage its resources responsibly; "
             "act with reasonable care and skill, taking advice when needed; and make sure the charity is "
             "accountable, including meeting statutory accounting and reporting requirements."),
        ],
    },
    {
        "key": "pb1_public_benefit", "publisher": "charity_commission", "monitor_method": "govuk_content",
        "title": "Public benefit: the public benefit requirement (PB1)",
        "url": "https://www.gov.uk/government/publications/public-benefit-the-public-benefit-requirement-pb1",
        "workflows": ["registration", "annual_compliance"], "rule_keys": [],
        "chunks": [
            ("pb1_requirement", "A charity's purposes must be for the public benefit", GUIDE,
             "A charity's purposes must be for the public benefit, and all charity trustees must have regard to the "
             "Commission's public benefit guidance. Registration applications and trustees' annual reports both ask "
             "how the charity's activities benefit the public. SanctumSure only drafts this wording from activities "
             "the church has recorded."),
        ],
    },
    {
        "key": "cc29_conflicts", "publisher": "charity_commission", "monitor_method": "govuk_content",
        "title": "Conflicts of interest: a guide for charity trustees (CC29)",
        "url": "https://www.gov.uk/government/publications/conflicts-of-interest-a-guide-for-charity-trustees-cc29",
        "workflows": ["trustees", "governance"], "rule_keys": [],
        "chunks": [
            ("cc29_purpose", "Managing conflicts of interest", GUIDE,
             "Trustees must act in the charity's best interests (CC3). The Commission's guide CC29 explains how "
             "trustees should identify, prevent and manage conflicts of interest and conflicts of loyalty. Recording "
             "declarations of interest each year is a common way of doing this; SanctumSure asks each trustee for "
             "one."),
        ],
    },
    {
        "key": "ico_special_category", "publisher": "ico", "monitor_method": "manual",
        "title": "ICO: special category data, what are the conditions for processing?",
        "url": "https://ico.org.uk/for-organisations/uk-gdpr-guidance-and-resources/lawful-basis/special-category-data/"
               "what-are-the-conditions-for-processing/",
        "workflows": ["data_protection"], "rule_keys": [],
        "chunks": [
            ("ico_religion", "Religious belief is special category data", LEG,
             "Under UK GDPR, information revealing a person's religious beliefs is special category data. To process "
             "it, an organisation needs a lawful basis under Article 6 and also one of the conditions in Article 9."),
            ("ico_9_2_d", "Limits of the not-for-profit bodies condition (Article 9(2)(d))", LEG,
             "Article 9(2)(d) lets a not-for-profit body with a religious aim process special category data in the "
             "course of its legitimate activities, with appropriate safeguards. It only covers members, former "
             "members and people in regular contact with the body in connection with its purposes, and the data must "
             "not be disclosed outside the body without consent. The ICO says it does not cover employee data. It "
             "does not cover every activity, so each processing purpose needs its own lawful basis and condition."),
        ],
    },
]
