"""Build the registration application pack (ZIP) for manual submission through the Charity
Commission's own online service. Contains trustees' private details: access is restricted
and every download is audited."""
import io
import json
import zipfile
from datetime import UTC, datetime

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import select
from sqlalchemy.orm import Session
from xml.sax.saxutils import escape

from app.config import get_settings
from app.documents.storage import storage
from app.models import ApplicationApproval, DocumentVersion, Organisation, RegistrationApplication, Trustee
from app.services import registration as reg
from app.services.documents import live_documents

SUPPORTING_TYPES = {"constitution", "trust_deed", "annual_accounts", "income_expenditure", "bank_statement",
                    "safeguarding_policy", "conflict_policy", "property_document", "lease", "affiliation_certificate"}

SUBMISSION_STEPS = [
    "Make sure every trustee has signed the Charity Commission's trustee declaration form by hand (the Commission does not accept electronic signatures). Scan the signed forms into one PDF.",
    "Have the church's main bank or building society details ready. SanctumSure does not store account numbers.",
    "Go to the Charity Commission's 'Register your charity' online service on GOV.UK and sign in or create an account.",
    "Copy the answers from the Application summary into the matching questions. Upload the governing document and income evidence from the documents folder.",
    "Upload the signed trustee declarations and submit.",
    "Record the submission date and the Commission's reference in SanctumSure (Registration > Record submission).",
    "When the Commission decides, upload its letter or email and record the outcome. SanctumSure only shows the church as registered once this is done.",
]


def _styles():
    ss = getSampleStyleSheet()
    ss.add(ParagraphStyle("Small", parent=ss["BodyText"], fontSize=8, textColor=colors.grey))
    ss.add(ParagraphStyle("Cell", parent=ss["BodyText"], fontSize=9, leading=11))
    return ss


def _pdf(title: str, story_fn) -> bytes:
    buf = io.BytesIO()
    s = get_settings()
    doc = SimpleDocTemplate(buf, pagesize=A4, title=title, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=16 * mm)
    ss = _styles()
    story = [Paragraph(escape(title), ss["Title"]),
             Paragraph(f"Prepared with {escape(s.product_name)} on {datetime.now(UTC):%d %B %Y}. "
                       "CONFIDENTIAL: contains personal information.", ss["Small"]), Spacer(1, 6)]
    story += story_fn(ss)
    doc.build(story)
    return buf.getvalue()


def _table(rows, widths, ss):
    data = [[Paragraph(escape(str(c)) if not isinstance(c, Paragraph) else c, ss["Cell"]) if not isinstance(c, Paragraph) else c for c in r] for r in rows]
    t = Table(data, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0b1f3a")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                           ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#c8d1e0")), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    return t


def _fmt(v) -> str:
    if v is True:
        return "Yes"
    if v is False:
        return "No"
    if isinstance(v, float):
        return f"£{v:,.2f}"
    return str(v)


def _source(src: dict | None) -> str:
    if not src:
        return ""
    t = src.get("type")
    return {"church_profile": "Church profile", "entered": "Entered by the church",
            "approved_draft": "Approved draft", "financial_year": "Financial records" + (" (verified accounts)" if src.get("verified") else ""),
            "document": f"Verified document: {src.get('document', '')}" + (f", page {src['page']}" if src.get("page") else "")}.get(t, t or "")


def build_pack(db: Session, a: RegistrationApplication) -> bytes:
    org = db.get(Organisation, a.organisation_id)
    comp = reg.completeness(db, a)
    trustees = db.execute(select(Trustee).where(Trustee.organisation_id == a.organisation_id, Trustee.status == "active")
                          .order_by(Trustee.full_name)).scalars().all()
    decl = reg.latest_declarations(db, a.organisation_id)
    approvals = db.execute(select(ApplicationApproval).where(ApplicationApproval.application_id == a.id)
                           .order_by(ApplicationApproval.created_at)).scalars().all()

    def summary(ss):
        out = [Paragraph(f"{escape(org.name)}: status {escape(a.status.replace('_', ' '))}, revision {a.revision}", ss["Heading3"])]
        if a.status in ("draft",):
            out.append(Paragraph("DRAFT: not yet approved by the trustees.", ss["Heading4"]))
        for sec, title in reg.SECTIONS.items():
            if sec == "D":
                rows = [["Trustee", "Role", "Lives in", "Details confirmed", "Eligibility declaration"]]
                for t in trustees:
                    d = decl.get((t.id, "eligibility"))
                    rows.append([t.full_name, t.trustee_role or "", t.country_of_residence or "",
                                 "Yes" if t.details_confirmed_at else "No", d.outcome.replace("_", " ") if d else "Not made"])
                out += [Paragraph(f"D. {title}", ss["Heading2"]), _table(rows, [45 * mm, 25 * mm, 30 * mm, 30 * mm, 40 * mm], ss),
                        Paragraph("Dates of birth and addresses are in the trustee details document.", ss["Small"])]
                continue
            if sec == "H":
                continue
            rows = [["Question", "Answer", "Where it came from"]]
            for k, (s, label, _) in reg.QUESTIONS.items():
                if s == sec:
                    rows.append([label, _fmt(a.answers[k]) if k in a.answers else "NOT ANSWERED", _source(a.sources.get(k))])
            out += [Paragraph(f"{sec}. {title}", ss["Heading2"]), _table(rows, [50 * mm, 85 * mm, 40 * mm], ss)]
        out += [Paragraph("Trustee approval", ss["Heading2"])]
        if approvals:
            rows = [["Trustee (typed name)", "Decision", "Revision", "When"]]
            rows += [[x.signed_name, x.decision.replace("_", " "), str(x.revision), f"{x.created_at:%d %b %Y %H:%M}"] for x in approvals]
            out.append(_table(rows, [60 * mm, 40 * mm, 20 * mm, 55 * mm], ss))
        else:
            out.append(Paragraph("No approvals recorded yet.", ss["BodyText"]))
        return out

    def outstanding(ss):
        out = [Paragraph("Outstanding matters", ss["Heading2"])]
        if comp.checks:
            rows = [["Section", "Priority", "What to do", "Type of requirement"]]
            label = {"blocking": "Must fix", "warning": "Check", "info": "For information"}
            rows += [[c.section, label[c.severity], c.message, c.classification.replace("_", " ")] for c in comp.checks]
            out.append(_table(rows, [15 * mm, 25 * mm, 100 * mm, 35 * mm], ss))
        else:
            out.append(Paragraph("Nothing outstanding.", ss["BodyText"]))
        out += [Paragraph("Final review checklist", ss["Heading2"])]
        for item in ["The legal name and objects match the governing document word for word.",
                     "Every trustee's name, date of birth and address are correct and complete.",
                     "The public benefit and activities answers describe only what the church actually does.",
                     "Income evidence is the latest accounts or a recent bank statement.",
                     "The trustees have approved this exact version of the application.",
                     "Each trustee has signed the Commission's trustee declaration form by hand."]:
            out.append(Paragraph("&#9744; " + escape(item), ss["BodyText"]))
        out += [Paragraph("How to submit", ss["Heading2"])]
        for i, step in enumerate(SUBMISSION_STEPS, 1):
            out.append(Paragraph(f"{i}. {escape(step)}", ss["BodyText"]))
        out.append(Paragraph("This pack is guidance to help you prepare. It is not legal advice and it is not submitted to the "
                             f"Commission by {escape(get_settings().product_name)}. Guidance: {reg.CC21B}", ss["Small"]))
        return out

    def trustee_pack(ss):
        out = [Paragraph("Use these details when completing the trustee section of the Commission's form. Each trustee "
                         "must also sign the Commission's trustee declaration form by hand.", ss["BodyText"])]
        for i, t in enumerate(trustees):
            if i:
                out.append(PageBreak())
            rows = [["Detail", "Value"], ["Full name", t.full_name], ["Previous names", t.previous_names or "None recorded"],
                    ["Date of birth", f"{t.date_of_birth:%d %B %Y}" if t.date_of_birth else "MISSING"],
                    ["Home address", t.home_address or "MISSING"], ["Email", t.email or ""], ["Phone", t.phone or ""],
                    ["Role", t.trustee_role or ""], ["Appointed", f"{t.appointment_date:%d %B %Y}" if t.appointment_date else ""]]
            d = decl.get((t.id, "eligibility"))
            rows.append(["Eligibility declaration in SanctumSure",
                         f"{d.outcome.replace('_', ' ')}, {d.declared_at:%d %b %Y}, typed name {d.signed_name}" if d else "Not made"])
            out += [Paragraph(escape(t.full_name), ss["Heading2"]), _table(rows, [55 * mm, 120 * mm], ss)]
        return out

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("01-application-summary.pdf", _pdf("Registration application summary", summary))
        z.writestr("02-outstanding-matters-and-checklist.pdf", _pdf("Outstanding matters and final checklist", outstanding))
        z.writestr("03-trustee-details-CONFIDENTIAL.pdf", _pdf("Trustee details for the application", trustee_pack))
        data = {"church": org.name, "status": a.status, "revision": a.revision, "answers": a.answers, "sources": a.sources,
                "checks": [c.__dict__ for c in comp.checks], "generated_at": datetime.now(UTC).isoformat()}
        z.writestr("application-data.json", json.dumps(data, indent=2, default=str))
        names = set()
        for d, t in live_documents(db, a.organisation_id):
            if t in SUPPORTING_TYPES and d.review_status == "verified" and d.current_version_id:
                v = db.get(DocumentVersion, d.current_version_id)
                name = f"documents/{t}-{v.original_filename}"
                while name in names:
                    name = name.replace("documents/", "documents/copy-", 1)
                names.add(name)
                z.writestr(name, storage().get(v.storage_key))
    return buf.getvalue()

