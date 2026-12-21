"""Phase 5 governance: policy types, example templates and plain-text safety checks.

Each policy type says what kind of expectation it is (spec section 28), so good practice is never
shown as law. Templates are examples only: a starting structure with prompts, which the trustees
must complete, check against their denomination's requirements, and adopt.
"""
from __future__ import annotations

import io
from datetime import date

from dateutil.relativedelta import relativedelta
from fastapi import HTTPException

from app.documents.redact import PATTERNS

SAFEGUARDING = "https://www.gov.uk/guidance/safeguarding-duties-for-charity-trustees"
CONFLICTS = "https://www.gov.uk/government/publications/conflicts-of-interest-a-guide-for-charity-trustees-cc29"
HSE = "https://www.hse.gov.uk/simple-health-safety/policy/index.htm"
ICO = "https://ico.org.uk/for-organisations/advice-for-small-organisations/"

# key: (label, classification, basis, source)
POLICY_TYPES: dict[str, tuple[str, str, str, str | None]] = {
    "safeguarding": ("Safeguarding policy", "commission_guidance",
                     "The Commission expects charities to have safeguarding policies and to review them at least once a year.", SAFEGUARDING),
    "conflicts_of_interest": ("Conflicts of interest policy", "good_practice",
                              "Trustees must manage conflicts of interest; a written policy is recommended good practice.", CONFLICTS),
    "financial_controls": ("Financial controls", "good_practice",
                           "Recommended good practice for protecting the church's money.", None),
    "health_safety": ("Health and safety policy", "legal_requirement",
                      "A written policy is required by law if the church employs five or more people; good practice otherwise.", HSE),
    "complaints": ("Complaints procedure", "good_practice", "Recommended good practice.", None),
    "data_protection": ("Data protection policy", "legal_requirement",
                        "UK GDPR requires appropriate measures, including data protection policies where proportionate.", ICO),
    "trustee_appointment": ("Trustee appointment procedure", "good_practice",
                            "How trustees are appointed is set by the governing document; a written procedure is good practice.", None),
    "risk_management": ("Risk management policy", "good_practice", "Recommended good practice.", None),
    "other": ("Other policy", "platform", "A policy the church keeps for its own purposes.", None),
}

INCIDENT_GUIDANCE = "https://www.gov.uk/guidance/how-to-report-a-serious-incident-in-your-charity"

TEMPLATE_NOTICE = ("EXAMPLE TEMPLATE. This is a starting structure only, not legal advice and not a finished policy. "
                   "Replace every [bracketed prompt] with the church's own arrangements, check it against your governing "
                   "document and any requirements of your denomination, and have the trustees approve it before adopting it.")

TEMPLATES: dict[str, list[tuple[str, str]]] = {
    "safeguarding": [
        ("Purpose", "[Explain why {church} has this policy and who it covers: everyone who works or volunteers with children or adults at risk.]"),
        ("Our commitment", "[State the trustees' commitment to keeping people safe. If your denomination publishes a model safeguarding policy, use that instead of this outline.]"),
        ("Safeguarding lead", "[Name the safeguarding lead and deputy, and how to contact them.]"),
        ("Safer recruitment", "[Describe how people are recruited for roles with children or adults at risk, including the checks the trustees require.]"),
        ("Responding to concerns", "[Describe what anyone should do if they are worried about someone, including when to contact the police or local authority.]"),
        ("Training", "[Say who must be trained, and how often.]"),
        ("Serious incidents", "[Explain how the trustees will consider whether an incident must be reported to the Charity Commission.]"),
        ("Review", "[Say when the trustees will review this policy: Commission guidance says at least once a year and after any serious incident.]"),
    ],
    "conflicts_of_interest": [
        ("Purpose", "[Explain that trustees of {church} must act only in the church's interests.]"),
        ("What a conflict is", "[Describe financial and loyalty conflicts, including those of connected people.]"),
        ("Declaring interests", "[Explain how trustees declare interests each year and at the start of each meeting.]"),
        ("Managing a conflict", "[Explain how a conflicted trustee takes no part in the decision, and how this is minuted.]"),
        ("Payments and benefits to trustees", "[State the governing document's rules on any payment or benefit to trustees.]"),
        ("Review", "[Say when the trustees will review this policy.]"),
    ],
    "financial_controls": [
        ("Purpose", "[Explain how {church} protects its money and assets.]"),
        ("Responsibilities", "[Say what the trustees, treasurer and others are responsible for.]"),
        ("Income", "[Describe how collections and donations are counted, recorded and banked, and by how many people.]"),
        ("Payments", "[Describe who can approve payments, and the limits that need more than one signatory.]"),
        ("Bank reconciliation and reporting", "[Say how often the bank is reconciled and figures reported to the trustees.]"),
        ("Review", "[Say when the trustees will review these controls.]"),
    ],
    "complaints": [
        ("Purpose", "[Explain how anyone can raise a complaint about {church}.]"),
        ("How to complain", "[Say who to contact and how.]"),
        ("What happens next", "[Describe timescales and who looks into complaints.]"),
        ("If you are not satisfied", "[Describe any further stage, such as your denomination.]"),
    ],
    "data_protection": [
        ("Purpose", "[Explain how {church} looks after personal information.]"),
        ("What we hold and why", "[List the kinds of personal information held, why, and the lawful basis for each.]"),
        ("Special category information", "[Explain how information revealing religious belief, health or other special categories is protected.]"),
        ("Keeping information secure", "[Describe who can access records and how they are kept safe.]"),
        ("How long we keep it", "[Set out retention periods.]"),
        ("People's rights", "[Explain how people can see, correct or ask to delete their information.]"),
        ("Breaches", "[Explain what happens if information is lost or seen by the wrong people.]"),
    ],
    "health_safety": [
        ("Statement of intent", "[State the trustees' commitment to health and safety at {church}.]"),
        ("Responsibilities", "[Name who is responsible for health and safety day to day.]"),
        ("Arrangements", "[Describe risk assessments, first aid, fire safety, accident recording and building checks.]"),
        ("Review", "[Say when this policy will be reviewed.]"),
    ],
}


def review_due(on: date, months: int) -> date:
    return on + relativedelta(months=months)


def policy_state(review_due_on: date | None, status: str, today: date) -> str:
    if status != "adopted":
        return status
    if review_due_on is None:
        return "no_review_date"
    if review_due_on < today:
        return "overdue"
    if (review_due_on - today).days <= 60:
        return "due_soon"
    return "current"


PERSONAL = {"email", "phone", "date_of_birth", "ni_number"}


def reject_personal_details(text: str | None, field: str) -> None:
    """Oversight records must not hold identifying details. Refuse obvious ones."""
    if not text:
        return
    for name, pat in PATTERNS:
        if name in PERSONAL and pat.search(text):
            raise HTTPException(422, f"Remove personal details from the {field} (for example email addresses, phone numbers or "
                                     "dates of birth). Record oversight information only, never details of a case or the people involved.")


def template_docx(key: str, church: str) -> bytes:
    from docx import Document
    label = POLICY_TYPES[key][0]
    d = Document()
    d.add_heading(f"{church}: {label}", 0)
    p = d.add_paragraph()
    r = p.add_run(TEMPLATE_NOTICE)
    r.bold = True
    for heading, body in TEMPLATES[key]:
        d.add_heading(heading, level=1)
        d.add_paragraph(body.format(church=church))
    d.add_heading("Approval", level=1)
    d.add_paragraph("[Adopted by the trustees on (date). Next review due (date).]")
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()
