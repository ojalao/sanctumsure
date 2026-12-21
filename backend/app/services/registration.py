"""Phase 3: declarations, application preparation, completeness checks, evidence-bound drafting
and approval rules.

Sources (checked 21 Dec 2026):
- How to register a charity (CC21b): https://www.gov.uk/guidance/how-to-register-your-charity-cc21b
- Automatic disqualification rules: https://www.gov.uk/guidance/automatic-disqualification-rules-for-charity-trustees-and-charity-senior-positions
Each completeness check is labelled with what kind of requirement it is, so the platform never
presents good practice as law.
"""
import hashlib
import json
import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (ApplicationApproval, ChurchActivity, ChurchProfile, DocumentExtraction, ExtractedField, FinancialYear, NarrativeDraft, RegistrationApplication, Trustee,
                        TrusteeDeclaration)
from app.services.documents import live_documents

CC21B = "https://www.gov.uk/guidance/how-to-register-your-charity-cc21b"
DISQ = "https://www.gov.uk/guidance/automatic-disqualification-rules-for-charity-trustees-and-charity-senior-positions"
PUBLIC_BENEFIT = "https://www.gov.uk/government/publications/public-benefit-the-public-benefit-requirement-pb1"

# Requirement classes (spec section 28: keep these distinct)
LEGAL, GUIDANCE, DENOMINATION, GOOD_PRACTICE, PLATFORM = (
    "legal_requirement", "commission_guidance", "denominational_requirement", "good_practice", "platform")

# ---------------------------------------------------------------- declarations

ELIGIBILITY_TEMPLATE_VERSION = "2026-12"
DISQUALIFICATION_QUESTIONS = [
    ("dishonesty_conviction", "I have an unspent conviction for an offence involving dishonesty or deception"),
    ("specified_offences", "I have an unspent conviction for a terrorism, money laundering or bribery offence, misconduct in public office, perjury or perverting the course of justice (or attempting, aiding or abetting any of these)"),
    ("commission_order", "I have been found guilty of disobeying an order or direction of the Charity Commission"),
    ("sex_offender_notification", "I am subject to notification requirements under Part 2 of the Sexual Offences Act 2003"),
    ("bankruptcy", "I am currently bankrupt, or subject to bankruptcy restrictions, an interim order or an individual voluntary arrangement"),
    ("debt_relief", "I am subject to a debt relief order, a debt relief restrictions order or an interim order"),
    ("director_disqualification", "I am disqualified from being a company director"),
    ("removed_as_trustee", "I have been removed as a trustee, officer, agent or employee of a charity by the Charity Commission or the High Court for misconduct or mismanagement (or from a Scottish charity by the court or OSCR)"),
    ("contempt_false_statement", "I have been found in contempt of court for making a false statement"),
    ("designated_person", "I am a designated person under anti-terrorism legislation"),
]
ELIGIBILITY_STATEMENT = (
    "I confirm that none of the statements I have ticked apply to me unless I have said so, that I am not "
    "disqualified from acting as a charity trustee under section 178 of the Charities Act 2011, that I am willing "
    "to act as a trustee, and that my personal details held by the church are correct. I understand that it is a "
    "criminal offence under section 60 of the Charities Act 2011 to knowingly or recklessly give false or "
    "misleading information to the Charity Commission. I understand this record is for the church's own "
    "readiness check: the Commission requires the trustee declaration form to be signed by hand.")
CONFLICT_TEMPLATE_VERSION = "2026-12"
CONFLICT_STATEMENT = (
    "I have listed any interests, payments or benefits that could conflict with my duty to act in the church's "
    "best interests, including those of people connected to me, and I will tell the trustees if this changes.")


def declaration_outcome(kind: str, answers: dict) -> str:
    if kind == "eligibility":
        return "needs_review" if any(answers.get(k) for k, _ in DISQUALIFICATION_QUESTIONS) or not answers.get("willing_to_act") else "clear"
    if kind == "conflicts_of_interest":
        return "needs_review" if (answers.get("interests") or answers.get("receives_payment_or_benefit")) else "clear"
    raise ValueError(kind)


def latest_declarations(db: Session, org_id: uuid.UUID) -> dict[tuple[uuid.UUID, str], TrusteeDeclaration]:
    out = {}
    for d in db.execute(select(TrusteeDeclaration).where(TrusteeDeclaration.organisation_id == org_id)
                        .order_by(TrusteeDeclaration.declared_at)).scalars():
        out[(d.trustee_id, d.kind)] = d
    return out


# ---------------------------------------------------------------- answers: prefill from verified records

SECTIONS = {
    "A": "Organisation details", "B": "Governing document", "C": "Charitable purposes and activities",
    "D": "Trustees", "E": "Finances", "F": "Property", "G": "Governance and safeguarding", "H": "Supporting evidence",
}

# answer key -> (section, label, kind)
QUESTIONS: dict[str, tuple[str, str, str]] = {
    "legal_name": ("A", "Legal name", "text"), "working_names": ("A", "Other names the church uses", "text"),
    "date_established": ("A", "Date established", "date"), "address": ("A", "Correspondence address", "text"),
    "postcode": ("A", "Postcode", "text"), "public_email": ("A", "Public email", "text"),
    "phone": ("A", "Public phone", "text"), "website": ("A", "Website", "text"),
    "legal_structure": ("A", "Legal structure", "text"), "denomination": ("A", "Denomination", "text"),
    "area_of_operation": ("A", "Where the church operates", "text"),
    "governing_document_type": ("B", "Type of governing document", "text"),
    "governing_document_date": ("B", "Date adopted", "date"),
    "objects": ("B", "Charitable objects (exact wording)", "longtext"),
    "trustee_appointment": ("B", "How trustees are appointed", "longtext"),
    "trustee_powers": ("B", "Trustee powers", "longtext"),
    "financial_provisions": ("B", "Financial provisions", "longtext"),
    "dissolution": ("B", "Dissolution clause", "longtext"),
    "purpose_description": ("C", "What the church is set up to do (plain English)", "narrative"),
    "activities_description": ("C", "What the church does", "narrative"),
    "public_benefit": ("C", "How the public benefits", "narrative"),
    "beliefs_summary": ("C", "Religious teachings and beliefs (summary)", "longtext"),
    "financial_year_end": ("E", "Financial year end", "text"),
    "latest_income": ("E", "Income for the latest financial year", "money"),
    "latest_expenditure": ("E", "Spending for the latest financial year", "money"),
    "latest_year_end": ("E", "Latest year end with figures", "date"),
    "has_bank_account": ("E", "The church has its own bank account", "bool"),
    "bank_name": ("E", "Bank or building society name", "text"),
    "owns_or_occupies_property": ("F", "The church owns or uses land or buildings", "bool"),
    "property_details": ("F", "Property details", "longtext"),
    "property_held_by": ("F", "Who holds the property (e.g. holding trustees, denominational trust corporation)", "text"),
    "lease_arrangements": ("F", "Leases", "longtext"),
    "trustee_benefits": ("G", "Will any trustee or connected person receive payment or benefit?", "bool"),
    "trustee_benefits_details": ("G", "Details of payments or benefits", "longtext"),
    "conflicts_policy": ("G", "The church has a conflicts of interest policy", "bool"),
    "works_with_vulnerable_people": ("G", "The church works with children or adults at risk", "bool"),
    "required_checks_done": ("G", "The trustees have carried out all legally required checks (e.g. DBS) for people working with children or adults at risk", "bool"),
    "safeguarding_lead": ("G", "Named safeguarding lead", "text"),
}
NARRATIVE_KEYS = ["purpose_description", "activities_description", "public_benefit"]

STRUCTURE_LABEL = {"unincorporated_association": "Unincorporated association", "trust": "Trust", "cio": "Charitable incorporated organisation (CIO)", "unknown": "Not sure",
                   "cio_foundation": "CIO (foundation model)", "cio_association": "CIO (association model)",
                   "charitable_company": "Charitable company", "other": "Other", "unsure": "Not sure"}


def _verified_field(db: Session, org_id: uuid.UUID, keys: list[str], doc_types: list[str]) -> tuple[object, dict] | None:
    """Most recent confirmed/corrected value for a field from a document of one of the given types."""
    docs = {d.id: (d, t) for d, t in live_documents(db, org_id) if t in doc_types}
    if not docs:
        return None
    rows = db.execute(select(ExtractedField, DocumentExtraction).join(
        DocumentExtraction, DocumentExtraction.id == ExtractedField.extraction_id).where(
        ExtractedField.organisation_id == org_id, ExtractedField.field_key.in_(keys),
        ExtractedField.status.in_(["confirmed", "corrected"])).order_by(ExtractedField.reviewed_at.desc())).all()
    from app.models import DocumentVersion
    for f, ex in rows:
        v = db.get(DocumentVersion, ex.version_id)
        if v and v.document_id in docs and docs[v.document_id][0].current_version_id == v.id:
            doc = docs[v.document_id][0]
            val = f.corrected_value if f.status == "corrected" else f.value
            return val, {"type": "document", "document_id": str(doc.id), "document": doc.name, "field": f.field_key,
                         "page": f.source_page, "verified": True}
    return None


def prefill(db: Session, org_id: uuid.UUID) -> tuple[dict, dict]:
    """Build answers only from the church profile and values a person has verified."""
    p: ChurchProfile = db.get(ChurchProfile, org_id)
    ans, src = {}, {}

    def put(k, v, s):
        if v not in (None, "", []):
            ans[k] = v
            src[k] = s
    prof = {"type": "church_profile"}
    put("legal_name", p.legal_name, prof)
    put("working_names", p.working_names, prof)
    put("date_established", p.date_established.isoformat() if p.date_established else None, prof)
    put("address", ", ".join(x for x in [p.address_line1, p.address_line2, p.town] if x) or None, prof)
    put("postcode", p.postcode, prof)
    put("public_email", p.email, prof)
    put("phone", p.phone, prof)
    put("website", p.website, prof)
    put("legal_structure", STRUCTURE_LABEL.get(p.legal_structure or "", p.legal_structure), prof)
    put("denomination", p.denomination_name or ("Independent" if p.is_independent else None), prof)
    if p.financial_year_end_month:
        put("financial_year_end", f"{p.financial_year_end_day} {date(2000, p.financial_year_end_month, 1):%B}", prof)
    gov_types = ["constitution", "trust_deed"]
    for key, fkey in [("objects", "charitable_purposes"), ("trustee_appointment", "trustee_appointment"),
                      ("trustee_powers", "trustee_powers"), ("financial_provisions", "financial_provisions"),
                      ("dissolution", "dissolution"), ("governing_document_date", "date_adopted")]:
        hit = _verified_field(db, org_id, [fkey], gov_types)
        if hit:
            put(key, hit[0], hit[1])
    gov = next(((d, t) for d, t in live_documents(db, org_id) if t in gov_types and d.review_status == "verified"), None)
    if gov:
        put("governing_document_type", {"constitution": "Constitution", "trust_deed": "Trust deed"}[gov[1]],
            {"type": "document", "document_id": str(gov[0].id), "document": gov[0].name, "verified": True})
    lead = _verified_field(db, org_id, ["safeguarding_lead"], ["safeguarding_policy"])
    if lead:
        put("safeguarding_lead", lead[0], lead[1])
    fy = db.execute(select(FinancialYear).where(FinancialYear.organisation_id == org_id)
                    .order_by(FinancialYear.year_end.desc())).scalars().first()
    if fy:
        s = {"type": "financial_year", "year_end": fy.year_end.isoformat(), "verified": fy.source == "verified_accounts"}
        put("latest_year_end", fy.year_end.isoformat(), s)
        put("latest_income", float(fy.gross_income) if fy.gross_income is not None else None, s)
        put("latest_expenditure", float(fy.total_expenditure) if fy.total_expenditure is not None else None, s)
    return ans, src


def answers_hash(answers: dict) -> str:
    return hashlib.sha256(json.dumps(answers, sort_keys=True, default=str).encode()).hexdigest()


# ---------------------------------------------------------------- completeness

@dataclass
class Check:
    section: str
    severity: str  # blocking | warning | info
    message: str
    classification: str
    source: str | None = None
    key: str | None = None


@dataclass
class Completeness:
    checks: list[Check] = field(default_factory=list)

    @property
    def blocking(self) -> list[Check]:
        return [c for c in self.checks if c.severity == "blocking"]

    def section_status(self) -> dict[str, str]:
        out = {}
        for s in SECTIONS:
            sev = {c.severity for c in self.checks if c.section == s}
            out[s] = "outstanding" if "blocking" in sev else ("review" if "warning" in sev else "complete")
        return out


def _age(dob: date, on: date) -> int:
    return on.year - dob.year - ((on.month, on.day) < (dob.month, dob.day))


def completeness(db: Session, app: RegistrationApplication, today: date | None = None) -> Completeness:
    today = today or datetime.now(UTC).date()
    org_id = app.organisation_id
    a = app.answers or {}
    p: ChurchProfile = db.get(ChurchProfile, org_id)
    c = Completeness()
    add = c.checks.append

    def need(key, cls=GUIDANCE, source=CC21B, severity="blocking", msg=None):
        if a.get(key) in (None, "", []):
            add(Check(QUESTIONS[key][0], severity, msg or f"Add: {QUESTIONS[key][1].lower()}.", cls, source, key))

    # A
    for k in ["legal_name", "address", "postcode", "legal_structure"]:
        need(k)
    need("public_email", severity="warning", msg="Add a public contact email if the church has one.")
    need("area_of_operation")
    if (p.country or "") not in ("england", "wales"):
        add(Check("A", "blocking", "The Charity Commission for England and Wales registers charities in England and Wales only.", LEGAL, None))
    # B
    for k in ["governing_document_type", "objects", "trustee_appointment", "dissolution"]:
        need(k, msg=f"Verify the governing document so we can fill in: {QUESTIONS[k][1].lower()}." if k != "governing_document_type"
             else "Upload the governing document and mark it as verified on the Documents page.")
    need("governing_document_date", severity="warning")
    # C
    activities = db.execute(select(ChurchActivity).where(ChurchActivity.organisation_id == org_id)).scalars().all()
    if not activities:
        add(Check("C", "blocking", "List at least one activity the church actually carries out.", PLATFORM, None))
    drafts = {d.section_key: d for d in db.execute(select(NarrativeDraft).where(
        NarrativeDraft.application_id == app.id, NarrativeDraft.status == "approved")).scalars()}
    for k in NARRATIVE_KEYS:
        if k not in drafts or a.get(k) != drafts[k].text:
            add(Check("C", "blocking", f"Draft, check and approve: {QUESTIONS[k][1].lower()}.",
                      GUIDANCE if k == "public_benefit" else PLATFORM, PUBLIC_BENEFIT if k == "public_benefit" else CC21B, k))
    if a.get("objects") and "religio" not in str(a["objects"]).lower() and "christian" not in str(a["objects"]).lower() \
            and "gospel" not in str(a["objects"]).lower():
        add(Check("C", "warning", "The objects do not clearly mention religion. A professional should check how the purposes are worded.", GUIDANCE, PUBLIC_BENEFIT, "objects"))
    # D
    trustees = db.execute(select(Trustee).where(Trustee.organisation_id == org_id, Trustee.status == "active")).scalars().all()
    decl = latest_declarations(db, org_id)
    if not trustees:
        add(Check("D", "blocking", "Add the church's trustees.", GUIDANCE, CC21B))
    elif len(trustees) < 3:
        add(Check("D", "warning", f"Only {len(trustees)} trustee(s) recorded. Having at least three trustees is widely recommended good practice; check what the governing document requires.", GOOD_PRACTICE, None))
    if p.number_of_trustees and trustees and p.number_of_trustees != len(trustees):
        add(Check("D", "warning", f"The church profile says {p.number_of_trustees} trustees but {len(trustees)} are recorded.", PLATFORM, None))
    for t in trustees:
        missing = [lbl for v, lbl in [(t.date_of_birth, "date of birth"), (t.home_address, "home address")] if not v]
        if missing:
            add(Check("D", "blocking", f"{t.full_name}: add {' and '.join(missing)}.", GUIDANCE, CC21B))
        if t.date_of_birth and _age(t.date_of_birth, today) < 18:
            add(Check("D", "warning", f"{t.full_name} is under 18. Take advice: the minimum age depends on the church's legal structure.", GUIDANCE, None))
        if not t.details_confirmed_at:
            add(Check("D", "blocking", f"{t.full_name} has not confirmed their details.", PLATFORM, None))
        e = decl.get((t.id, "eligibility"))
        if not e:
            add(Check("D", "blocking", f"{t.full_name} has not completed the eligibility declaration.", LEGAL, DISQ))
        elif e.outcome == "needs_review":
            add(Check("D", "blocking", f"{t.full_name}'s eligibility declaration needs review before applying. Take advice: a waiver may be needed.", LEGAL, DISQ))
        cdecl = decl.get((t.id, "conflicts_of_interest"))
        if not cdecl:
            add(Check("D", "warning", f"{t.full_name} has not completed the conflicts of interest declaration.", GOOD_PRACTICE, None))
        if t.country_of_residence and t.country_of_residence.lower() not in ("united kingdom", "uk", "england", "wales", "scotland", "northern ireland"):
            add(Check("D", "info", f"{t.full_name} lives outside the UK. Their full overseas address is still needed.", GUIDANCE, CC21B))
    # E
    need("financial_year_end")
    income = a.get("latest_income")
    is_cio = (p.legal_structure or "").startswith("cio")
    if income in (None, ""):
        add(Check("E", "blocking", "Record the church's income for its latest financial year.", GUIDANCE, CC21B, "latest_income"))
    else:
        inc = Decimal(str(income))
        if not is_cio and inc <= 5000:
            add(Check("E", "blocking", "Income is £5,000 or less. The Commission only registers non-CIO charities above £5,000 except in limited cases. Re-run the eligibility check.", LEGAL, "https://www.legislation.gov.uk/ukpga/2011/25/section/30"))
        fy = db.execute(select(FinancialYear).where(FinancialYear.organisation_id == org_id)
                        .order_by(FinancialYear.year_end.desc())).scalars().first()
        if fy and fy.gross_income is not None and abs(Decimal(fy.gross_income) - inc) > 1:
            add(Check("E", "warning", f"The income in the application (£{inc:,.0f}) differs from the latest financial year record (£{fy.gross_income:,.0f}).", PLATFORM, None, "latest_income"))
        if not is_cio:
            types = {t for d, t in live_documents(db, org_id) if d.review_status == "verified"}
            if not types & {"annual_accounts", "income_expenditure", "bank_statement"}:
                add(Check("E", "blocking", "Upload and verify evidence that income is over £5,000: the latest accounts or a recent bank statement.", GUIDANCE, CC21B))
    if a.get("has_bank_account") is None:
        add(Check("E", "blocking", "Say whether the church has its own bank account. (SanctumSure does not store account numbers: you enter them directly on the Commission's form.)", GUIDANCE, CC21B, "has_bank_account"))
    # F
    if a.get("owns_or_occupies_property") is None:
        add(Check("F", "blocking", "Say whether the church owns or uses land or buildings.", PLATFORM, None, "owns_or_occupies_property"))
    elif a.get("owns_or_occupies_property") and not a.get("property_held_by"):
        add(Check("F", "warning", "Say who holds the church's property (for example holding trustees or a denominational trust corporation).", GOOD_PRACTICE, None, "property_held_by"))
    # G
    if a.get("trustee_benefits") is None:
        add(Check("G", "blocking", "Say whether any trustee or connected person will receive payment or benefit.", GUIDANCE, CC21B, "trustee_benefits"))
    elif a.get("trustee_benefits") and not a.get("trustee_benefits_details"):
        add(Check("G", "blocking", "Give details of the payments or benefits, and the power in the governing document that allows them.", GUIDANCE, CC21B, "trustee_benefits_details"))
    if a.get("works_with_vulnerable_people") is None:
        add(Check("G", "blocking", "Say whether the church works with children or adults at risk.", GUIDANCE, CC21B, "works_with_vulnerable_people"))
    elif a.get("works_with_vulnerable_people"):
        if not a.get("required_checks_done"):
            add(Check("G", "blocking", "The trustees must confirm they have carried out all legally required checks before applying.", GUIDANCE, CC21B, "required_checks_done"))
        keys = {k["key"]: k for k in _key_docs(db, org_id)}
        if keys["safeguarding_policy"]["status"] != "verified":
            add(Check("G", "warning", "Upload and verify the safeguarding policy.", GOOD_PRACTICE, None))
        need("safeguarding_lead", cls=GOOD_PRACTICE, source=None, severity="warning")
    if not a.get("conflicts_policy"):
        add(Check("G", "info", "A written conflicts of interest policy is recommended.", GOOD_PRACTICE, None, "conflicts_policy"))
    # H
    keys = {k["key"]: k for k in _key_docs(db, org_id)}
    if keys["constitution"]["status"] != "verified":
        add(Check("H", "blocking", "A verified copy of the governing document is needed for the application (as a PDF, signed as necessary).", GUIDANCE, CC21B))
    if p.legal_structure == "charitable_company":
        add(Check("H", "info", "Charitable companies also need the certificate of incorporation.", GUIDANCE, CC21B))
    # Only relevant while preparing: once this application led to registration the check is meaningless.
    if (p.already_registered or p.registration_status == "registered") and app.status in ("draft", "awaiting_approval", "approved"):
        add(Check("A", "blocking", "The church record says it is already registered.", PLATFORM, None))
    return c


def _key_docs(db, org_id):
    from app.services.documents import key_document_status
    return key_document_status(db, org_id)


# ---------------------------------------------------------------- evidence-bound drafting

def _ev(kind: str, id_: str, label: str) -> dict:
    return {"type": kind, "id": id_, "label": label}


def draft_narrative(db: Session, app: RegistrationApplication, section_key: str) -> list[dict]:
    """Template drafting. Every sentence is built from recorded facts and lists them as evidence.
    Nothing is added that the church has not recorded."""
    org_id = app.organisation_id
    p: ChurchProfile = db.get(ChurchProfile, org_id)
    a = app.answers or {}
    name = a.get("legal_name") or p.legal_name or "The church"
    acts = db.execute(select(ChurchActivity).where(ChurchActivity.organisation_id == org_id)
                      .order_by(ChurchActivity.created_at)).scalars().all()
    area = a.get("area_of_operation")
    out: list[dict] = []
    if section_key == "purpose_description":
        if a.get("objects"):
            out.append({"text": f"{name}'s governing document sets out its purposes as: \"{str(a['objects']).strip()}\"",
                        "evidence": [_ev("answer", "objects", "Charitable objects from the verified governing document")]})
        if p.denomination_name:
            out.append({"text": f"The church is part of the {p.denomination_name}.", "evidence": [_ev("church_profile", "denomination_name", "Church profile")]})
        if area:
            out.append({"text": f"It serves {area}.", "evidence": [_ev("answer", "area_of_operation", "Area of operation")]})
    elif section_key == "activities_description":
        for x in acts:
            s = x.name.rstrip(".")
            if x.frequency:
                s += f" ({x.frequency.lower()})"
            if x.description:
                s += f": {x.description.strip().rstrip('.')}"
            out.append({"text": s + ".", "evidence": [_ev("activity", str(x.id), x.name)]})
    elif section_key == "public_benefit":
        public = [x for x in acts if x.open_to_public]
        for x in public:
            who = f" for {x.who_benefits.strip().rstrip('.')}" if x.who_benefits else ""
            out.append({"text": f"{x.name.rstrip('.')} is open to the public{who}.", "evidence": [_ev("activity", str(x.id), x.name)]})
        for x in acts:
            if not x.open_to_public and x.who_benefits:
                out.append({"text": f"{x.name.rstrip('.')} benefits {x.who_benefits.strip().rstrip('.')}.", "evidence": [_ev("activity", str(x.id), x.name)]})
        if area and public:
            out.append({"text": f"These activities are available to people in {area}.", "evidence": [_ev("answer", "area_of_operation", "Area of operation")]})
        if a.get("trustee_benefits") is False:
            out.append({"text": "No trustee or person connected to a trustee receives payment or other benefit from the church.",
                        "evidence": [_ev("answer", "trustee_benefits", "Trustee benefits answer")]})
    else:
        raise ValueError(section_key)
    return out


def ai_draft_narrative(db: Session, app: RegistrationApplication, section_key: str) -> tuple[list[dict], str | None]:
    """Optional AI rewording, constrained to the same facts. Any sentence without valid evidence ids is dropped."""
    from app.documents import ai as ai_mod
    facts = draft_narrative(db, app, section_key)
    prov = ai_mod.provider()
    if prov is None or not hasattr(prov, "reword"):
        return facts, None
    from app.models import AIProcessingLog
    allowed = {e["id"] for s in facts for e in s["evidence"]}
    entry = AIProcessingLog(organisation_id=app.organisation_id, provider=prov.name, model=getattr(prov, "model", None),
                            purpose=f"narrative_drafting:{section_key}", input_chars=sum(len(s["text"]) for s in facts),
                            redactions={}, outcome="error")
    db.add(entry)
    try:
        sentences, model = prov.reword(section_key, facts)
    except ai_mod.AIUnavailable:
        return facts, None
    entry.outcome, entry.model = "ok", model
    kept = [s for s in sentences if s.get("evidence") and all(e.get("id") in allowed for e in s["evidence"])]
    return (kept or facts), model


def approvals_status(db: Session, app: RegistrationApplication) -> dict:
    trustees = db.execute(select(Trustee).where(Trustee.organisation_id == app.organisation_id, Trustee.status == "active")).scalars().all()
    current = db.execute(select(ApplicationApproval).where(ApplicationApproval.application_id == app.id,
                                                           ApplicationApproval.revision == app.revision,
                                                           ApplicationApproval.answers_hash == app.answers_hash)
                         .order_by(ApplicationApproval.created_at)).scalars().all()
    latest = {}
    for x in current:
        latest[x.trustee_id] = x
    approved = [t for t in trustees if latest.get(t.id) and latest[t.id].decision == "approved"]
    changes = [t for t in trustees if latest.get(t.id) and latest[t.id].decision == "changes_requested"]
    n = len(trustees)
    needed = n if app.approval_rule == "all" else n // 2 + 1
    return {"trustees": n, "needed": needed, "approved": len(approved), "changes_requested": len(changes),
            "met": n > 0 and len(approved) >= needed and not changes,
            "by_trustee": {str(t.id): (latest[t.id].decision if t.id in latest else None) for t in trustees}}


def outstanding_documents(db: Session, org_id: uuid.UUID) -> list[dict]:
    return [k for k in _key_docs(db, org_id) if k["status"] != "verified"]

