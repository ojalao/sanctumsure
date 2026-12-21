"""Phase 5: the annual compliance cycle.

Sixteen steps per financial year (spec section 13). Duties and deadlines come from the effective-
dated rules engine, never from figures in this file. Steps that need a person's judgement are
confirmed by a person; steps that can be checked from records are checked from records.

Sources (checked 21 Dec 2026):
- Prepare a charity annual return: https://www.gov.uk/guidance/prepare-a-charity-annual-return
- Annual return question guide 2025 and 2026:
  https://www.gov.uk/government/publications/charity-annual-return-2025-and-2026-question-guide
- How to report a serious incident: https://www.gov.uk/guidance/how-to-report-a-serious-incident-in-your-charity
- Safeguarding and protecting people: https://www.gov.uk/guidance/safeguarding-duties-for-charity-trustees
- Charity accounts and reporting: https://www.gov.uk/government/publications/charity-accounts
"""
from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal

from dateutil.relativedelta import relativedelta
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.compliance import annual_duties, return_requirements
from app.models import (ChurchActivity, ChurchProfile, ComplianceApproval, ComplianceYear, DocumentRecord, FinancialYear,
                        GovernancePolicy, NarrativeDraft, Organisation, RegistrationApplication, SafeguardingOversight,
                        SeriousIncident, Trustee, TrusteeDeclaration)
from app.services.registration import STRUCTURE_LABEL, prefill
from app.services.rules import RuleSetNotFound, accounts_key_for, active_rule_set

LEGAL, GUIDANCE, DENOMINATION, GOOD_PRACTICE, PLATFORM = (
    "legal_requirement", "commission_guidance", "denominational_requirement", "good_practice", "platform")

PREPARE_RETURN = "https://www.gov.uk/guidance/prepare-a-charity-annual-return"
QUESTION_GUIDE = "https://www.gov.uk/government/publications/charity-annual-return-2025-and-2026-question-guide"
SERIOUS_INCIDENTS = "https://www.gov.uk/guidance/how-to-report-a-serious-incident-in-your-charity"
SAFEGUARDING = "https://www.gov.uk/guidance/safeguarding-duties-for-charity-trustees"
CHARITY_ACCOUNTS = "https://www.gov.uk/government/publications/charity-accounts"

# key, label, who can act ("compliance" | "finance"), plain-English help
STEPS: list[tuple[str, str, str, str]] = [
    ("open", "Open the compliance year", "compliance", "Start the year's checklist for one financial year end."),
    ("confirm_details", "Confirm church details", "compliance", "Check the church's name, address and contact details are still right."),
    ("confirm_trustees", "Confirm trustee information", "compliance", "Check who the trustees are, and record anyone who joined or left during the year."),
    ("governing_document", "Review the governing document", "compliance", "Record whether the constitution or trust deed changed this year."),
    ("upload_accounts", "Upload the latest accounts", "finance", "Choose the year's accounts from the church's documents (and the examiner's or auditor's report if one is needed)."),
    ("extract_financials", "Take the figures from the accounts", "finance", "Income, spending and assets come from the verified accounts."),
    ("validate_figures", "Check the figures", "finance", "Automatic checks on the figures before they are used."),
    ("tar", "Prepare the trustees' annual report", "compliance", "Upload the report, or prepare a draft here from the church's records."),
    ("annual_return", "Prepare the annual return information", "compliance", "Gather the answers you will need for the Commission's online annual return."),
    ("safeguarding", "Review safeguarding", "compliance", "Check the safeguarding lead, policy review and training are up to date."),
    ("conflicts", "Review conflicts of interest", "compliance", "Check every trustee has made this year's conflicts of interest declaration."),
    ("serious_incidents", "Review serious incidents", "compliance", "The trustees consider whether anything happened this year that should be reported."),
    ("trustee_approval", "Trustees approve", "compliance", "The trustees approve the accounts, report and annual return information."),
    ("record_submission", "Record the submission", "compliance", "After filing through the Commission's online service, record the date and reference."),
    ("archive", "Archive the year", "compliance", "Lock the year's records so they cannot change."),
    ("schedule_next", "Schedule next year's review", "compliance", "The next year's checklist is opened automatically."),
]
STEP_KEYS = [s[0] for s in STEPS]
MANUAL_STEPS = {"confirm_details", "confirm_trustees", "governing_document", "validate_figures", "annual_return", "safeguarding",
                "conflicts", "serious_incidents", "extract_financials", "tar"}
BEFORE_APPROVAL = STEP_KEYS[1:12]

INCIDENT_CATEGORIES = {
    "safeguarding": "Protecting people and safeguarding incidents",
    "financial_crime": "Fraud, theft, cyber-crime or money laundering",
    "unverified_donation": "Large donation from an unknown or unverifiable source, or suspicious financial activity",
    "financial_loss": "Other significant financial loss",
    "terrorism_extremism": "Links to terrorism or extremism",
    "other_significant": "Other significant incident (e.g. insolvency, loss of banking, significant data breach, partner incident)",
}


@dataclass
class Check:
    key: str
    message: str
    severity: str  # blocking | warning | info
    classification: str = PLATFORM
    source: str | None = None


@dataclass
class StepView:
    key: str
    number: int
    label: str
    help: str
    actor: str
    status: str  # done | not_required | ready | pending | blocked
    detail: str | None = None
    checks: list[Check] = field(default_factory=list)
    record: dict | None = None
    data: dict = field(default_factory=dict)


def year_start(year_end: date) -> date:
    return year_end - relativedelta(years=1) + relativedelta(days=1)


def is_registered(p: ChurchProfile) -> bool:
    return bool(p.already_registered) or p.registration_status == "registered"


def financial_year(db: Session, cy: ComplianceYear) -> FinancialYear | None:
    return db.execute(select(FinancialYear).where(FinancialYear.organisation_id == cy.organisation_id,
                                                  FinancialYear.year_end == cy.year_end)).scalars().first()


def compute_duties(db: Session, cy: ComplianceYear) -> dict:
    """Duties for this year from the rules in force for its year end. Income falls back to the
    church's estimate (flagged) until the year's accounts give a figure."""
    p: ChurchProfile = db.get(ChurchProfile, cy.organisation_id)
    fy = financial_year(db, cy)
    income = fy.gross_income if fy and fy.gross_income is not None else p.estimated_annual_income
    basis = ("verified_accounts" if fy and fy.source == "verified_accounts" and fy.gross_income is not None
             else "self_declared" if fy and fy.gross_income is not None else "estimate" if income is not None else "none")
    registered = is_registered(p)
    if income is None:
        return {"basis": "none", "registered": registered, "duties": [], "notes": ["Add the year's income to see which duties apply."]}
    try:
        rs = active_rule_set(db, accounts_key_for(p.legal_structure), cy.year_end)
        ar = active_rule_set(db, "annual_return.england_wales", cy.year_end)
    except RuleSetNotFound as e:
        return {"basis": basis, "registered": registered, "duties": [], "notes": [str(e)]}
    res = annual_duties(structure=p.legal_structure or "unincorporated_association", registered=registered,
                        gross_income=Decimal(income), gross_assets=Decimal(fy.gross_assets) if fy and fy.gross_assets is not None else None,
                        year_end=cy.year_end, rules=rs.values(), rule_set_key=rs.key, rule_set_version=rs.version)
    extra = return_requirements(registered=registered, gross_income=Decimal(income), duties=res.duties, return_rules=ar.values())
    out = res.to_dict()
    cites = {r.key: {"title": r.citation_title, "url": r.citation_url, "classification": r.classification}
             for r in [*rs.rules, *ar.rules]}
    out["duties"] += [{**asdict(d), "deadline": None} for d in extra]
    for d in out["duties"]:
        seen: set[str] = set()
        d["citations"] = [c for k in d["rule_keys"] if k in cites
                          for c in [cites[k]] if not (c["url"] + c["title"] in seen or seen.add(c["url"] + c["title"]))]
        d["classification"] = d["citations"][0]["classification"] if d["citations"] else LEGAL
    out.update({"basis": basis, "registered": registered, "gross_income": float(income),
                "annual_return_rule_set": {"key": ar.key, "version": ar.version}})
    return out


def duty(duties: dict, key: str) -> dict | None:
    return next((d for d in duties.get("duties", []) if d["key"] == key and d["required"]), None)


def deadline_for(duties: dict) -> date | None:
    for k in ("annual_return", "annual_update", "submit_accounts_tar"):
        d = duty(duties, k)
        if d and d.get("deadline"):
            return date.fromisoformat(d["deadline"])
    return None


def _stamp(user_id: uuid.UUID | None, **data) -> dict:
    return {"status": "done", "by": str(user_id) if user_id else None, "at": datetime.now(UTC).isoformat(), **data}


def initial_steps(user_id: uuid.UUID | None, note: str = "Opened") -> dict:
    return {"open": _stamp(user_id, note=note)}


def _doc_ok(db: Session, org_id: uuid.UUID, doc_id) -> DocumentRecord | None:
    if not doc_id:
        return None
    d = db.get(DocumentRecord, uuid.UUID(str(doc_id)))
    return d if d and d.organisation_id == org_id else None


def trustee_checks(db: Session, cy: ComplianceYear) -> tuple[list[Check], dict]:
    start = year_start(cy.year_end)
    ts = db.execute(select(Trustee).where(Trustee.organisation_id == cy.organisation_id)).scalars().all()
    active = [t for t in ts if t.status == "active"]
    joined = [t.full_name for t in ts if t.appointment_date and start <= t.appointment_date <= cy.year_end]
    left = [t.full_name for t in ts if t.resignation_date and start <= t.resignation_date <= cy.year_end]
    stale = [t.full_name for t in active if not t.details_confirmed_at or t.details_confirmed_at.date() < start]
    checks = []
    if not active:
        checks.append(Check("no_trustees", "There are no active trustees on record.", "blocking", LEGAL))
    if stale:
        checks.append(Check("unconfirmed", f"Not confirmed their own details since {start:%d %b %Y}: {', '.join(stale)}.", "warning", GOOD_PRACTICE))
    return checks, {"active": [t.full_name for t in active], "joined": joined, "left": left}


def figure_checks(db: Session, cy: ComplianceYear, duties: dict) -> tuple[list[Check], dict]:
    p: ChurchProfile = db.get(ChurchProfile, cy.organisation_id)
    fy = financial_year(db, cy)
    checks: list[Check] = []
    data: dict = {}
    if fy is None or fy.gross_income is None:
        checks.append(Check("income_missing", "The year's total income is not recorded yet.", "blocking", LEGAL))
    if fy is None or fy.total_expenditure is None:
        checks.append(Check("expenditure_missing", "The year's total spending is not recorded yet.", "blocking", LEGAL))
    if fy:
        data = {"gross_income": float(fy.gross_income) if fy.gross_income is not None else None,
                "total_expenditure": float(fy.total_expenditure) if fy.total_expenditure is not None else None,
                "gross_assets": float(fy.gross_assets) if fy.gross_assets is not None else None, "source": fy.source}
        if fy.source != "verified_accounts":
            checks.append(Check("not_verified", "The figures were typed in by hand, not taken from verified accounts.", "warning", PLATFORM))
        prev = db.execute(select(FinancialYear).where(FinancialYear.organisation_id == cy.organisation_id,
                                                      FinancialYear.year_end < cy.year_end)
                          .order_by(FinancialYear.year_end.desc())).scalars().first()
        if prev and prev.gross_income and fy.gross_income is not None:
            change = (Decimal(fy.gross_income) - Decimal(prev.gross_income)) / Decimal(prev.gross_income)
            data["income_change_pct"] = round(float(change) * 100, 1)
            if abs(change) > Decimal("0.5"):
                checks.append(Check("income_swing", f"Income changed by {float(change) * 100:+.0f}% from the year ended "
                                    f"{prev.year_end:%d %b %Y}. Check the figure, and explain the change in the trustees' report.", "warning", GOOD_PRACTICE))
        if fy.gross_income is not None and fy.total_expenditure is not None and fy.total_expenditure > fy.gross_income * Decimal("1.25"):
            checks.append(Check("spending_over_income", "Spending is well above income this year. The trustees' report should explain "
                                "how this was funded (for example from reserves).", "info", GOOD_PRACTICE))
    if p.financial_year_end_month and (cy.year_end.month, cy.year_end.day) != (p.financial_year_end_month, p.financial_year_end_day):
        checks.append(Check("fye_mismatch", "This year end does not match the church's usual financial year end.", "warning", PLATFORM))
    if not _doc_ok(db, cy.organisation_id, cy.accounts_document_id):
        checks.append(Check("no_accounts", "Choose the year's accounts document.", "blocking", LEGAL, CHARITY_ACCOUNTS))
    if duty(duties, "examiner_report") and not _doc_ok(db, cy.organisation_id, cy.examiner_report_document_id):
        checks.append(Check("no_examiner_report", "The accounts must be independently examined or audited. Add the examiner's or "
                            "auditor's report.", "blocking", LEGAL, CHARITY_ACCOUNTS))
    if duties.get("basis") in ("estimate", "none"):
        checks.append(Check("duties_on_estimate", "Duties are based on the church's estimated income until the year's figures are recorded.", "info"))
    return checks, data


def safeguarding_checks(db: Session, cy: ComplianceYear, today: date) -> tuple[list[Check], dict]:
    sg = db.get(SafeguardingOversight, cy.organisation_id)
    try:
        gv = active_rule_set(db, "governance.review_cycles", cy.year_end).values()
    except RuleSetNotFound:
        gv = {"safeguarding_policy_review_months": 12, "safeguarding_training_refresh_months": 36}
    checks: list[Check] = []
    pol = db.execute(select(GovernancePolicy).where(GovernancePolicy.organisation_id == cy.organisation_id,
                                                    GovernancePolicy.policy_type == "safeguarding",
                                                    GovernancePolicy.status == "adopted")).scalars().first()
    if pol is None:
        checks.append(Check("no_policy", "No adopted safeguarding policy is recorded.", "warning", GUIDANCE, SAFEGUARDING))
    else:
        last = pol.last_reviewed_on or pol.adopted_on
        if last is None or last < today - relativedelta(months=int(gv["safeguarding_policy_review_months"])):
            checks.append(Check("policy_review", "The safeguarding policy has not been reviewed in the last "
                                f"{gv['safeguarding_policy_review_months']} months. Commission guidance says at least once a year.",
                                "warning", GUIDANCE, SAFEGUARDING))
    if sg is None or not sg.lead_name:
        checks.append(Check("no_lead", "No safeguarding lead is named.", "warning", GUIDANCE, SAFEGUARDING))
    if sg is None or not sg.last_training_on:
        checks.append(Check("no_training", "No safeguarding training date is recorded.", "warning", GUIDANCE, SAFEGUARDING))
    elif sg.last_training_on < today - relativedelta(months=int(gv["safeguarding_training_refresh_months"])):
        checks.append(Check("training_old", f"The last recorded training was {sg.last_training_on:%d %b %Y}, more than "
                            f"{gv['safeguarding_training_refresh_months']} months ago (platform default; follow your denomination's "
                            "refresher period).", "warning", PLATFORM))
    overdue = [a for a in (sg.actions if sg else []) if not a.get("done_on") and a.get("due") and a["due"] < today.isoformat()]
    if overdue:
        checks.append(Check("overdue_actions", f"{len(overdue)} safeguarding action(s) are overdue.", "warning", GOOD_PRACTICE))
    return checks, {"lead": sg.lead_name if sg else None, "last_training_on": sg.last_training_on.isoformat() if sg and sg.last_training_on else None,
                    "policy_last_reviewed": (pol.last_reviewed_on or pol.adopted_on).isoformat() if pol and (pol.last_reviewed_on or pol.adopted_on) else None}


def conflict_checks(db: Session, cy: ComplianceYear) -> tuple[list[Check], dict]:
    start = year_start(cy.year_end)
    active = db.execute(select(Trustee).where(Trustee.organisation_id == cy.organisation_id, Trustee.status == "active")).scalars().all()
    decls = db.execute(select(TrusteeDeclaration).where(TrusteeDeclaration.organisation_id == cy.organisation_id,
                                                        TrusteeDeclaration.kind == "conflicts_of_interest")
                       .order_by(TrusteeDeclaration.declared_at)).scalars().all()
    latest = {d.trustee_id: d for d in decls}
    missing = [t.full_name for t in active if t.id not in latest or latest[t.id].declared_at.date() < start]
    review = [t.full_name for t in active if t.id in latest and latest[t.id].outcome == "needs_review"]
    checks = []
    if missing:
        checks.append(Check("missing", f"No conflicts of interest declaration since {start:%d %b %Y}: {', '.join(missing)}.", "warning",
                            GOOD_PRACTICE))
    if review:
        checks.append(Check("declared_interests", f"Declared interests the trustees should consider: {', '.join(review)}.", "info", LEGAL))
    return checks, {"declared": len(active) - len(missing), "trustees": len(active)}


def incidents_in_scope(db: Session, cy: ComplianceYear) -> list[SeriousIncident]:
    start = year_start(cy.year_end)
    rows = db.execute(select(SeriousIncident).where(SeriousIncident.organisation_id == cy.organisation_id)
                      .order_by(SeriousIncident.became_aware_on)).scalars().all()
    return [i for i in rows if start <= i.became_aware_on <= cy.year_end or i.status == "under_consideration"]


def incident_checks(db: Session, cy: ComplianceYear, duties: dict) -> tuple[list[Check], dict]:
    inc = incidents_in_scope(db, cy)
    open_ = [i for i in inc if i.status == "under_consideration"]
    checks = []
    if open_:
        checks.append(Check("undecided", f"{len(open_)} matter(s) are still under consideration. The trustees must decide whether "
                            "to report each one before this step can be completed.", "blocking", GUIDANCE, SERIOUS_INCIDENTS))
    if duty(duties, "serious_incident_declaration"):
        checks.append(Check("declaration", "The annual return will ask the trustees to declare there were no serious incidents in "
                            "the year that should have been reported but were not. Any unreported incident must be reported first.",
                            "info", GUIDANCE, SERIOUS_INCIDENTS))
    return checks, {"in_year": len(inc), "reported": sum(i.status == "reported" for i in inc),
                    "not_reportable": sum(i.status == "decided_not_reportable" for i in inc), "undecided": len(open_)}


def pack_hash(db: Session, cy: ComplianceYear) -> str:
    fy = financial_year(db, cy)
    content = {"year_end": cy.year_end.isoformat(), "revision": cy.revision,
               "figures": [str(fy.gross_income), str(fy.total_expenditure), str(fy.gross_assets)] if fy else None,
               "accounts": str(cy.accounts_document_id), "examiner": str(cy.examiner_report_document_id),
               "tar_document": str(cy.tar_document_id), "tar": cy.tar_sections, "return": cy.return_answers,
               "steps": {k: {kk: vv for kk, vv in v.items() if kk not in ("at",)} for k, v in sorted((cy.steps or {}).items())
                         if k in BEFORE_APPROVAL}}
    return hashlib.sha256(json.dumps(content, sort_keys=True, default=str).encode()).hexdigest()


def approvals_status(db: Session, cy: ComplianceYear) -> dict:
    trustees = db.execute(select(Trustee).where(Trustee.organisation_id == cy.organisation_id, Trustee.status == "active")).scalars().all()
    rows = db.execute(select(ComplianceApproval).where(ComplianceApproval.compliance_year_id == cy.id,
                                                       ComplianceApproval.revision == cy.revision,
                                                       ComplianceApproval.pack_hash == (cy.pack_hash or ""))
                      .order_by(ComplianceApproval.created_at)).scalars().all()
    latest = {r.trustee_id: r for r in rows}
    approved = sum(1 for t in trustees if t.id in latest and latest[t.id].decision == "approved")
    changes = sum(1 for t in trustees if t.id in latest and latest[t.id].decision == "changes_requested")
    n = len(trustees)
    needed = n if cy.approval_rule == "all" else n // 2 + 1
    return {"trustees": n, "needed": needed, "approved": approved, "changes_requested": changes,
            "met": n > 0 and approved >= needed and not changes,
            "by_trustee": [{"trustee_id": str(t.id), "name": t.full_name,
                            "decision": latest[t.id].decision if t.id in latest else None,
                            "comment": latest[t.id].comment if t.id in latest else None} for t in trustees]}


def tar_draft(db: Session, cy: ComplianceYear) -> list[dict]:
    """Suggested trustees' annual report sections, written only from the church's own records.

    Where the records do not say something, the section holds a bracketed prompt for the trustees
    instead of invented text. The headings are suggestions: check the Commission's reporting
    guidance for what a report must contain for the church's size.
    """
    org = db.get(Organisation, cy.organisation_id)
    p: ChurchProfile = db.get(ChurchProfile, cy.organisation_id)
    ans, src = prefill(db, cy.organisation_id)
    fy = financial_year(db, cy)
    trustees = db.execute(select(Trustee).where(Trustee.organisation_id == cy.organisation_id)).scalars().all()
    start = year_start(cy.year_end)
    serving = [t.full_name for t in trustees if (not t.appointment_date or t.appointment_date <= cy.year_end)
               and (not t.resignation_date or t.resignation_date >= start)]
    acts = db.execute(select(ChurchActivity).where(ChurchActivity.organisation_id == cy.organisation_id)
                      .order_by(ChurchActivity.created_at)).scalars().all()
    app = db.execute(select(RegistrationApplication).where(RegistrationApplication.organisation_id == cy.organisation_id)
                     .order_by(RegistrationApplication.created_at.desc())).scalars().first()
    pb = None
    if app:
        pb = db.execute(select(NarrativeDraft).where(NarrativeDraft.application_id == app.id, NarrativeDraft.section_key == "public_benefit",
                                                     NarrativeDraft.status == "approved").order_by(NarrativeDraft.created_at.desc())).scalars().first()
    sections = []

    def add(key, heading, text, evidence, placeholder=False):
        sections.append({"key": key, "heading": heading, "text": text, "evidence": evidence, "placeholder": placeholder})

    ref = [f"Name: {p.legal_name or org.name}"]
    if p.charity_number:
        ref.append(f"Registered charity number: {p.charity_number}")
    if ans.get("address"):
        ref.append(f"Address: {ans['address']}{', ' + ans['postcode'] if ans.get('postcode') else ''}")
    ref.append(f"Trustees who served during the year: {', '.join(serving) if serving else '[List the trustees who served during the year]'}")
    add("reference", "Reference and administrative details", "\n".join(ref), [{"type": "church_profile"}, {"type": "trustee_register"}],
        placeholder=not serving)
    if ans.get("objects"):
        add("objectives", "Objectives and activities", f"The church's objects, as set out in its governing document, are: {ans['objects']}",
            [src["objects"]])
    else:
        add("objectives", "Objectives and activities", "[Set out the church's objects from its governing document]", [], True)
    if acts:
        lines = [f"- {a.name}" + (f" ({a.frequency})" if a.frequency else "") + (f": {a.description}" if a.description else "") for a in acts]
        add("activities", "Main activities during the year", "The church's main activities were:\n" + "\n".join(lines),
            [{"type": "activity", "id": str(a.id), "label": a.name} for a in acts])
    else:
        add("activities", "Main activities during the year", "[Describe what the church did during the year]", [], True)
    add("achievements", "Achievements and performance", "[Trustees to describe what the church achieved during the year and how "
        "its activities helped it carry out its purposes]", [], True)
    if pb:
        add("public_benefit", "Public benefit", pb.text + "\n\nThe trustees confirm they have had regard to the Charity Commission's "
            "guidance on public benefit.", [{"type": "approved_narrative", "id": str(pb.id), "label": "Approved public benefit statement"}])
    else:
        add("public_benefit", "Public benefit", "[Explain how the church's activities benefit the public, and confirm the trustees have "
            "had regard to the Charity Commission's public benefit guidance]", [], True)
    if fy and fy.gross_income is not None and fy.total_expenditure is not None:
        net = Decimal(fy.gross_income) - Decimal(fy.total_expenditure)
        txt = (f"For the year ended {cy.year_end:%d %B %Y} the church's total income was £{Decimal(fy.gross_income):,.0f} and total "
               f"spending was £{Decimal(fy.total_expenditure):,.0f}, giving a {'surplus' if net >= 0 else 'deficit'} of £{abs(net):,.0f}. "
               "[Add the trustees' reserves policy and any significant changes]")
        add("financial_review", "Financial review", txt, [{"type": "financial_year", "year_end": cy.year_end.isoformat(),
                                                           "verified": fy.source == "verified_accounts"}], True)
    else:
        add("financial_review", "Financial review", "[Summarise income, spending and reserves for the year]", [], True)
    struct = []
    if p.legal_structure:
        struct.append(f"The church is a {STRUCTURE_LABEL.get(p.legal_structure, p.legal_structure).lower()}")
    if ans.get("governing_document_type"):
        struct.append(f"governed by its {ans['governing_document_type'].lower()}")
    if p.denomination_name:
        struct.append(f"and is affiliated to {p.denomination_name}")
    txt = (" ".join(struct) + ". " if struct else "") + (f"Trustees are appointed as follows: {ans['trustee_appointment']}" if ans.get(
        "trustee_appointment") else "[Explain how trustees are appointed]")
    add("structure", "Structure, governance and management", txt, [{"type": "church_profile"}] + ([src["trustee_appointment"]] if
        ans.get("trustee_appointment") else []), not ans.get("trustee_appointment"))
    add("approval", "Approval", "Approved by the trustees on [date] and signed on their behalf by [name].", [], True)
    return sections


def has_placeholders(sections: list[dict] | None) -> bool:
    return any("[" in s["text"] and "]" in s["text"] for s in sections or [])


def return_prep(db: Session, cy: ComplianceYear, duties: dict) -> dict:
    """What the church will need to hand when filing. The exact questions depend on income and
    charity type; the Commission's question guide for the year is linked rather than copied."""
    fy = financial_year(db, cy)
    active = db.execute(select(Trustee).where(Trustee.organisation_id == cy.organisation_id, Trustee.status == "active")).scalars().all()
    kind = "annual_return" if duty(duties, "annual_return") else "annual_update" if duty(duties, "annual_update") else None
    items = [
        {"label": "Financial year end", "value": cy.year_end.isoformat()},
        {"label": "Total income", "value": float(fy.gross_income) if fy and fy.gross_income is not None else None},
        {"label": "Total spending", "value": float(fy.total_expenditure) if fy and fy.total_expenditure is not None else None},
    ]
    if kind == "annual_return":
        items += [{"label": "Number of trustees", "value": len(active)},
                  {"label": "Contact details confirmed", "value": (cy.steps or {}).get("confirm_details", {}).get("status") == "done"}]
    docs = []
    if duty(duties, "submit_accounts_tar"):
        docs = ["Accounts", "Trustees' annual report"] + (["Independent examiner's or auditor's report"] if duty(duties, "examiner_report") else [])
    return {"kind": kind, "items": items, "documents_to_upload": docs,
            "serious_incident_declaration": bool(duty(duties, "serious_incident_declaration")),
            "question_guide": QUESTION_GUIDE, "how_to": PREPARE_RETURN}


def build_view(db: Session, cy: ComplianceYear, today: date | None = None) -> dict:
    today = today or datetime.now(UTC).date()
    duties = cy.duties if cy.status not in ("open",) and cy.duties else compute_duties(db, cy)
    registered = duties.get("registered", False)
    s = cy.steps or {}
    views: list[StepView] = []
    for i, (key, label, actor, hlp) in enumerate(STEPS, start=1):
        rec = s.get(key)
        v = StepView(key, i, label, hlp, actor, "pending", record=rec)
        if key == "confirm_trustees":
            v.checks, v.data = trustee_checks(db, cy)
        elif key == "upload_accounts":
            acc = _doc_ok(db, cy.organisation_id, cy.accounts_document_id)
            ex = _doc_ok(db, cy.organisation_id, cy.examiner_report_document_id)
            need_ex = bool(duty(duties, "examiner_report"))
            v.data = {"accounts": {"id": str(acc.id), "name": acc.name} if acc else None,
                      "examiner_report": {"id": str(ex.id), "name": ex.name} if ex else None, "examiner_report_needed": need_ex}
            if acc and (ex or not need_ex):
                v.status = "done"
            elif need_ex and acc and not ex:
                v.checks.append(Check("no_examiner_report", "Add the independent examiner's or auditor's report.", "blocking", LEGAL, CHARITY_ACCOUNTS))
        elif key == "extract_financials":
            fy = financial_year(db, cy)
            v.data = {"source": fy.source if fy else None,
                      "gross_income": float(fy.gross_income) if fy and fy.gross_income is not None else None,
                      "total_expenditure": float(fy.total_expenditure) if fy and fy.total_expenditure is not None else None,
                      "gross_assets": float(fy.gross_assets) if fy and fy.gross_assets is not None else None}
            if fy and fy.source == "verified_accounts" and fy.gross_income is not None and fy.total_expenditure is not None:
                v.status = "done"
                v.detail = "Taken from verified accounts"
            elif fy and fy.gross_income is not None:
                v.checks.append(Check("hand_typed", "Figures were typed in by hand. Verify them from the accounts document, or confirm "
                                      "them with a note.", "warning", PLATFORM))
        elif key == "validate_figures":
            v.checks, v.data = figure_checks(db, cy, duties)
        elif key == "tar":
            v.data = {"document": None, "sections": cy.tar_sections, "status": cy.tar_status,
                      "send_to_commission": bool(duty(duties, "submit_accounts_tar")),
                      "has_placeholders": has_placeholders(cy.tar_sections)}
            d = _doc_ok(db, cy.organisation_id, cy.tar_document_id)
            if d:
                v.data["document"] = {"id": str(d.id), "name": d.name}
            if d or cy.tar_status == "reviewed":
                v.status = "done"
            if not registered:
                v.checks.append(Check("excepted_tar", "While the church is not registered it does not send a report to the "
                                      "Commission. Preparing one is still good practice for the trustees and members.", "info", GOOD_PRACTICE))
        elif key == "annual_return":
            v.data = return_prep(db, cy, duties)
            if not registered:
                v.status, v.detail = "not_required", "Not required while the church is not registered"
        elif key == "safeguarding":
            v.checks, v.data = safeguarding_checks(db, cy, today)
        elif key == "conflicts":
            v.checks, v.data = conflict_checks(db, cy)
        elif key == "serious_incidents":
            v.checks, v.data = incident_checks(db, cy, duties)
        elif key == "trustee_approval":
            v.data = approvals_status(db, cy)
            if cy.status in ("approved", "submitted", "archived"):
                v.status = "done"
        elif key == "record_submission":
            if not registered:
                v.status, v.detail = "not_required", "Not required while the church is not registered"
            elif cy.submitted_on:
                v.status, v.detail = "done", f"Filed {cy.submitted_on:%d %b %Y}, reference {cy.submission_reference}"
        elif key == "archive":
            if cy.archived_at:
                v.status = "done"
        elif key == "schedule_next":
            if cy.archived_at:
                v.status = "done"
        if rec and rec.get("status") in ("done", "not_required") and key in MANUAL_STEPS | {"open"}:
            v.status = rec["status"]
            if rec.get("note"):
                v.detail = rec["note"]
        if v.status == "pending":
            v.status = "blocked" if any(c.severity == "blocking" for c in v.checks) else "ready"
        views.append(v)
    by = {v.key: v for v in views}
    pre_done = all(by[k].status in ("done", "not_required") for k in BEFORE_APPROVAL)
    if by["trustee_approval"].status != "done" and not pre_done:
        by["trustee_approval"].status = "blocked"
        by["trustee_approval"].detail = "Complete steps 2 to 12 first"
    done = sum(v.status in ("done", "not_required") for v in views)
    dl = cy.deadline
    return {
        "id": str(cy.id), "organisation_id": str(cy.organisation_id), "year_end": cy.year_end.isoformat(),
        "year_start": year_start(cy.year_end).isoformat(), "status": cy.status, "revision": cy.revision,
        "deadline": dl.isoformat() if dl else None, "days_to_deadline": (dl - today).days if dl else None,
        "progress": round(100 * done / len(views)), "steps": [asdict(v) for v in views], "duties": duties,
        "approval_rule": cy.approval_rule, "submitted_on": cy.submitted_on.isoformat() if cy.submitted_on else None,
        "submission_reference": cy.submission_reference, "archived_at": cy.archived_at.isoformat() if cy.archived_at else None,
        "ready_for_approval": pre_done, "registered": registered,
    }


def traffic_light(cy: ComplianceYear | None, today: date) -> tuple[str, str]:
    """(status, detail) for the church dashboard."""
    if cy is None:
        return "not_started", "No compliance year opened yet"
    if cy.status == "archived":
        return "done", f"Year ended {cy.year_end:%d %b %Y} completed"
    if cy.status == "submitted":
        filed = f" filed {cy.submitted_on:%d %b %Y}" if cy.submitted_on else " filed"
        return "done", f"Year ended {cy.year_end:%d %b %Y}{filed}"
    if cy.deadline:
        days = (cy.deadline - today).days
        if days < 0:
            return "outstanding", f"Year ended {cy.year_end:%d %b %Y}: overdue since {cy.deadline:%d %b %Y}"
        return "waiting", f"Year ended {cy.year_end:%d %b %Y}: due {cy.deadline:%d %b %Y}"
    return "waiting", f"Year ended {cy.year_end:%d %b %Y} in progress"
