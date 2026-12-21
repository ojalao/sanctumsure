"""Phase 5 API: annual compliance years (16 steps), trustees' report drafting, trustee approval,
recording the filing, archiving, and reminder settings.

SanctumSure never files with the Charity Commission. The church files its annual return through
the Commission's own online service and records the date and reference here.
"""
import io
import uuid
from datetime import UTC, date, datetime
from typing import Literal

from dateutil.relativedelta import relativedelta
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import client_ip, current_user, get_db
from app.models import (ChurchProfile, ComplianceApproval, ComplianceSettings, ComplianceYear, DocumentRecord, Membership,
                        Notification, Organisation, OrgType, Trustee, User)
from app.security.rbac import P, permissions_for
from app.services import audit
from app.services import compliance as cs
from app.services.access import require

router = APIRouter(tags=["annual compliance"])


def _church(db: Session, user: User, org_id: uuid.UUID, perm: P) -> tuple[Organisation, set[P]]:
    org, roles = require(db, user.id, org_id, perm)
    if org.type != OrgType.church:
        raise HTTPException(404, "Church not found")
    return org, permissions_for(roles)


def _year(db: Session, user: User, year_id: uuid.UUID, perm: P = P.finance_view) -> tuple[ComplianceYear, set[P]]:
    cy = db.get(ComplianceYear, year_id)
    if cy is None:
        raise HTTPException(404, "Compliance year not found")
    _, perms = _church(db, user, cy.organisation_id, perm)
    return cy, perms


def _can_act(perms: set[P], actor: str) -> bool:
    return P.compliance_manage in perms or (actor == "finance" and P.finance_edit in perms)


def _out(db: Session, cy: ComplianceYear, perms: set[P], user: User) -> dict:
    db.flush()
    v = cs.build_view(db, cy)
    me = db.execute(select(Trustee).where(Trustee.organisation_id == cy.organisation_id, Trustee.user_id == user.id,
                                          Trustee.status == "active")).scalars().first()
    v["can"] = {"manage": P.compliance_manage in perms, "finance": P.finance_edit in perms or P.compliance_manage in perms,
                "approve": me is not None and P.application_approve in perms, "my_trustee_id": str(me.id) if me else None,
                "my_trustee_name": me.full_name if me else None}
    return v


def _editable(cy: ComplianceYear) -> None:
    if cy.status != "open":
        raise HTTPException(409, "This year is waiting for or has trustee approval. Withdraw the approval request to make changes."
                            if cy.status == "awaiting_approval" else "This year can no longer be changed")


def _refresh_duties(db: Session, cy: ComplianceYear) -> None:
    d = cs.compute_duties(db, cy)
    cy.duties = d
    cy.deadline = cs.deadline_for(d)


# ---------------------------------------------------------------- years

class OpenYearIn(BaseModel):
    year_end: date


@router.get("/api/churches/{org_id}/compliance/years")
def list_years(org_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> dict:
    org, perms = _church(db, user, org_id, P.finance_view)
    p = db.get(ChurchProfile, org.id)
    rows = db.execute(select(ComplianceYear).where(ComplianceYear.organisation_id == org.id)
                      .order_by(ComplianceYear.year_end.desc())).scalars().all()
    today = datetime.now(UTC).date()
    out = []
    for cy in rows:
        v = cs.build_view(db, cy, today)
        st, detail = cs.traffic_light(cy, today)
        out.append({"id": v["id"], "year_end": v["year_end"], "status": cy.status, "progress": v["progress"],
                    "deadline": v["deadline"], "days_to_deadline": v["days_to_deadline"], "light": st, "detail": detail})
    suggested = None
    if p.financial_year_end_month and p.financial_year_end_day:
        from app.services.church import last_year_end
        suggested = last_year_end(p, today)
        if suggested and any(r.year_end == suggested for r in rows):
            suggested = None
    return {"years": out, "registered": cs.is_registered(p), "suggested_year_end": suggested.isoformat() if suggested else None,
            "can_manage": P.compliance_manage in perms}


@router.post("/api/churches/{org_id}/compliance/years", status_code=201)
def open_year(org_id: uuid.UUID, body: OpenYearIn, request: Request, db: Session = Depends(get_db, scope="function"),
              user: User = Depends(current_user)) -> dict:
    org, perms = _church(db, user, org_id, P.compliance_manage)
    if body.year_end > datetime.now(UTC).date() + relativedelta(years=1):
        raise HTTPException(422, "That year end is too far in the future")
    if db.execute(select(ComplianceYear).where(ComplianceYear.organisation_id == org.id,
                                               ComplianceYear.year_end == body.year_end)).scalars().first():
        raise HTTPException(409, "A compliance year for that year end already exists")
    p = db.get(ChurchProfile, org.id)
    cy = ComplianceYear(organisation_id=org.id, year_end=body.year_end, status="open", steps=cs.initial_steps(user.id),
                        registered_at_open=cs.is_registered(p), return_answers={}, opened_by=user.id)
    db.add(cy)
    db.flush()
    _refresh_duties(db, cy)
    audit.record(db, action="compliance_year.opened", entity_type="compliance_year", entity_id=cy.id, organisation_id=org.id,
                 actor_user_id=user.id, after={"year_end": body.year_end.isoformat(), "deadline": cy.deadline.isoformat() if cy.deadline else None},
                 ip=client_ip(request))
    return _out(db, cy, perms, user)


@router.get("/api/compliance-years/{year_id}")
def get_year(year_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> dict:
    cy, perms = _year(db, user, year_id)
    if cy.status == "open":
        _refresh_duties(db, cy)
    return _out(db, cy, perms, user)


class StepIn(BaseModel):
    note: str | None = Field(None, max_length=2000)
    changed: bool | None = None
    evidence_document_id: uuid.UUID | None = None
    reviewed_on: date | None = None
    answers: dict | None = None
    declaration_confirmed: bool | None = None


@router.post("/api/compliance-years/{year_id}/steps/{key}")
def complete_step(year_id: uuid.UUID, key: str, body: StepIn, request: Request, db: Session = Depends(get_db, scope="function"),
                  user: User = Depends(current_user)) -> dict:
    cy, perms = _year(db, user, year_id)
    meta = {k: (lbl, actor) for k, lbl, actor, _ in cs.STEPS}
    if key not in cs.MANUAL_STEPS or key == "tar":
        raise HTTPException(404, "This step is completed by its own action")
    if not _can_act(perms, meta[key][1]):
        raise HTTPException(403, "You do not have permission to complete this step")
    _editable(cy)
    _refresh_duties(db, cy)
    view = {s["key"]: s for s in cs.build_view(db, cy)["steps"]}[key]
    blocking = [c["message"] for c in view["checks"] if c["severity"] == "blocking"]
    if blocking:
        raise HTTPException(409, {"message": "This step has outstanding items", "missing": blocking})
    data: dict = {}
    if key == "governing_document":
        if body.changed is None:
            raise HTTPException(422, "Say whether the governing document changed during the year")
        if body.changed:
            doc = db.get(DocumentRecord, body.evidence_document_id) if body.evidence_document_id else None
            if doc is None or doc.organisation_id != cy.organisation_id:
                raise HTTPException(422, "Upload the amended governing document (or the resolution) and select it")
            if not body.note:
                raise HTTPException(422, "Describe what changed")
            data["evidence_document_id"] = str(doc.id)
        data["changed"] = body.changed
    elif key == "extract_financials":
        if view["status"] == "done":
            raise HTTPException(409, "The figures already come from verified accounts")
        if not view["data"].get("gross_income") and view["data"].get("gross_income") != 0:
            raise HTTPException(409, "Record the year's income first")
        if not body.note:
            raise HTTPException(422, "Explain where the hand-typed figures came from")
    elif key == "annual_return":
        if view["status"] == "not_required":
            raise HTTPException(409, "No annual return is needed while the church is not registered")
        cy.return_answers = {**(cy.return_answers or {}), **(body.answers or {})}
    elif key == "safeguarding":
        if not body.reviewed_on:
            raise HTTPException(422, "Enter the date the trustees reviewed safeguarding")
        data["reviewed_on"] = body.reviewed_on.isoformat()
    elif key == "serious_incidents":
        if not body.reviewed_on:
            raise HTTPException(422, "Enter the date the trustees considered serious incidents")
        data["reviewed_on"] = body.reviewed_on.isoformat()
        if cs.duty(cy.duties or {}, "serious_incident_declaration"):
            if not body.declaration_confirmed:
                raise HTTPException(422, "Confirm the trustees can make the annual return's serious incident declaration, or report "
                                         "any unreported incident first")
            data["declaration_confirmed"] = True
    steps = dict(cy.steps or {})
    steps[key] = cs._stamp(user.id, note=body.note, **data)
    cy.steps = steps
    audit.record(db, action=f"compliance_year.step.{key}", entity_type="compliance_year", entity_id=cy.id,
                 organisation_id=cy.organisation_id, actor_user_id=user.id, after={"note": body.note, **data}, ip=client_ip(request))
    return _out(db, cy, perms, user)


@router.delete("/api/compliance-years/{year_id}/steps/{key}")
def reopen_step(year_id: uuid.UUID, key: str, request: Request, db: Session = Depends(get_db, scope="function"),
                user: User = Depends(current_user)) -> dict:
    cy, perms = _year(db, user, year_id, P.compliance_manage)
    _editable(cy)
    if key not in cs.MANUAL_STEPS or key not in (cy.steps or {}):
        raise HTTPException(404, "Nothing to undo for this step")
    steps = dict(cy.steps)
    before = steps.pop(key)
    cy.steps = steps
    audit.record(db, action=f"compliance_year.step_reopened.{key}", entity_type="compliance_year", entity_id=cy.id,
                 organisation_id=cy.organisation_id, actor_user_id=user.id, before=before, ip=client_ip(request))
    return _out(db, cy, perms, user)


class DocsIn(BaseModel):
    accounts_document_id: uuid.UUID | None = None
    examiner_report_document_id: uuid.UUID | None = None
    tar_document_id: uuid.UUID | None = None


@router.put("/api/compliance-years/{year_id}/documents")
def set_documents(year_id: uuid.UUID, body: DocsIn, request: Request, db: Session = Depends(get_db, scope="function"),
                  user: User = Depends(current_user)) -> dict:
    cy, perms = _year(db, user, year_id)
    if not _can_act(perms, "finance"):
        raise HTTPException(403, "You do not have permission to change the year's documents")
    _editable(cy)
    changes = {}
    for k in ("accounts_document_id", "examiner_report_document_id", "tar_document_id"):
        if k not in body.model_fields_set:
            continue
        v = getattr(body, k)
        if v is not None:
            d = db.get(DocumentRecord, v)
            if d is None or d.organisation_id != cy.organisation_id or d.archived_at is not None:
                raise HTTPException(422, "Choose one of the church's current documents")
        setattr(cy, k, v)
        changes[k] = str(v) if v else None
    audit.record(db, action="compliance_year.documents", entity_type="compliance_year", entity_id=cy.id,
                 organisation_id=cy.organisation_id, actor_user_id=user.id, after=changes, ip=client_ip(request))
    return _out(db, cy, perms, user)


# ---------------------------------------------------------------- trustees' annual report

@router.post("/api/compliance-years/{year_id}/tar/draft")
def draft_tar(year_id: uuid.UUID, request: Request, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> dict:
    cy, perms = _year(db, user, year_id, P.compliance_manage)
    _editable(cy)
    cy.tar_sections, cy.tar_status = cs.tar_draft(db, cy), "draft"
    audit.record(db, action="compliance_year.tar_drafted", entity_type="compliance_year", entity_id=cy.id,
                 organisation_id=cy.organisation_id, actor_user_id=user.id, after={"sections": len(cy.tar_sections)}, ip=client_ip(request))
    return _out(db, cy, perms, user)


class TarSectionIn(BaseModel):
    key: str
    text: str = Field(max_length=20000)


class TarIn(BaseModel):
    sections: list[TarSectionIn]


@router.put("/api/compliance-years/{year_id}/tar")
def edit_tar(year_id: uuid.UUID, body: TarIn, request: Request, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> dict:
    cy, perms = _year(db, user, year_id, P.compliance_manage)
    _editable(cy)
    if not cy.tar_sections:
        raise HTTPException(409, "Prepare a draft first")
    edits = {s.key: s.text for s in body.sections}
    out = []
    for s in cy.tar_sections:
        if s["key"] in edits and edits[s["key"]] != s["text"]:
            s = {**s, "text": edits[s["key"]], "edited_by_person": True}
        out.append(s)
    cy.tar_sections, cy.tar_status = out, "draft"
    audit.record(db, action="compliance_year.tar_edited", entity_type="compliance_year", entity_id=cy.id,
                 organisation_id=cy.organisation_id, actor_user_id=user.id, after={"sections": sorted(edits)}, ip=client_ip(request))
    return _out(db, cy, perms, user)


@router.post("/api/compliance-years/{year_id}/tar/reviewed")
def tar_reviewed(year_id: uuid.UUID, request: Request, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> dict:
    cy, perms = _year(db, user, year_id, P.compliance_manage)
    _editable(cy)
    if not cy.tar_sections:
        raise HTTPException(409, "Prepare a draft first")
    if cs.has_placeholders(cy.tar_sections):
        raise HTTPException(409, "Replace every [bracketed prompt] with the church's own words first")
    cy.tar_status = "reviewed"
    audit.record(db, action="compliance_year.tar_reviewed", entity_type="compliance_year", entity_id=cy.id,
                 organisation_id=cy.organisation_id, actor_user_id=user.id, ip=client_ip(request))
    return _out(db, cy, perms, user)


def _docx(title: str, intro: str, blocks: list[tuple[str, str]]) -> bytes:
    from docx import Document
    d = Document()
    d.add_heading(title, 0)
    if intro:
        d.add_paragraph(intro).italic = True
    for h, txt in blocks:
        d.add_heading(h, level=1)
        for para in txt.split("\n"):
            d.add_paragraph(para)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


@router.get("/api/compliance-years/{year_id}/tar.docx")
def download_tar(year_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> Response:
    cy, _ = _year(db, user, year_id)
    if not cy.tar_sections:
        raise HTTPException(404, "No draft report yet")
    org = db.get(Organisation, cy.organisation_id)
    status = "Reviewed by the church" if cy.tar_status == "reviewed" else "DRAFT: not yet reviewed"
    data = _docx(f"{org.name}: Trustees' annual report for the year ended {cy.year_end:%d %B %Y}",
                 f"{status}. Prepared from the church's own records in SanctumSure. The trustees are responsible for its content.",
                 [(s["heading"], s["text"]) for s in cy.tar_sections])
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    headers={"Content-Disposition": f'attachment; filename="trustees-report-{cy.year_end.isoformat()}.docx"',
                             "Cache-Control": "no-store, private"})


@router.get("/api/compliance-years/{year_id}/summary.docx")
def download_summary(year_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> Response:
    """Year summary for the trustees: duties, figures, checklist and approvals. No personal details beyond names."""
    cy, perms = _year(db, user, year_id)
    v = _out(db, cy, perms, user)
    org = db.get(Organisation, cy.organisation_id)
    duties = "\n".join(f"{'Required' if d['required'] else 'Not required'}: {d['label']}. {d['explanation']}"
                       + (f" Due {d['deadline']}." if d.get("deadline") else "") for d in v["duties"].get("duties", []))
    figs = next(s for s in v["steps"] if s["key"] == "extract_financials")["data"]
    figures = "\n".join(f"{k.replace('_', ' ').capitalize()}: {('£{:,.0f}'.format(figs[k])) if isinstance(figs.get(k), (int, float)) else '-'}"
                        for k in ("gross_income", "total_expenditure", "gross_assets"))
    steps = "\n".join(f"{s['number']}. {s['label']}: {s['status'].replace('_', ' ')}" + (f" ({s['detail']})" if s.get("detail") else "")
                      for s in v["steps"])
    ap = next(s for s in v["steps"] if s["key"] == "trustee_approval")["data"]
    approvals = "\n".join(f"{t['name']}: {t['decision'] or 'no decision yet'}" for t in ap["by_trustee"])
    data = _docx(f"{org.name}: annual compliance summary, year ended {cy.year_end:%d %B %Y}",
                 "Duties are worked out from the rules in force for this year end. This is a preparation record, not a filing.",
                 [("Duties", duties or "-"), ("Figures", figures), ("Checklist", steps), ("Trustee decisions", approvals or "-")])
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    headers={"Content-Disposition": f'attachment; filename="compliance-summary-{cy.year_end.isoformat()}.docx"',
                             "Cache-Control": "no-store, private"})


# ---------------------------------------------------------------- approval, filing, archive

class ApprovalRuleIn(BaseModel):
    approval_rule: Literal["majority", "all"]


@router.put("/api/compliance-years/{year_id}/approval-rule")
def set_rule(year_id: uuid.UUID, body: ApprovalRuleIn, request: Request, db: Session = Depends(get_db, scope="function"),
             user: User = Depends(current_user)) -> dict:
    cy, perms = _year(db, user, year_id, P.compliance_manage)
    _editable(cy)
    cy.approval_rule = body.approval_rule
    audit.record(db, action="compliance_year.approval_rule", entity_type="compliance_year", entity_id=cy.id,
                 organisation_id=cy.organisation_id, actor_user_id=user.id, after={"rule": body.approval_rule}, ip=client_ip(request))
    return _out(db, cy, perms, user)


@router.post("/api/compliance-years/{year_id}/request-approval")
def request_approval(year_id: uuid.UUID, request: Request, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> dict:
    cy, perms = _year(db, user, year_id, P.compliance_manage)
    _editable(cy)
    _refresh_duties(db, cy)
    v = cs.build_view(db, cy)
    if not v["ready_for_approval"]:
        todo = [f"{s['number']}. {s['label']}" for s in v["steps"] if s["key"] in cs.BEFORE_APPROVAL and s["status"] not in ("done", "not_required")]
        raise HTTPException(409, {"message": "Some steps are not complete", "missing": todo})
    cy.pack_hash = cs.pack_hash(db, cy)
    cy.status = "awaiting_approval"
    org = db.get(Organisation, cy.organisation_id)
    for t in db.execute(select(Trustee).where(Trustee.organisation_id == cy.organisation_id, Trustee.status == "active",
                                              Trustee.user_id.is_not(None))).scalars():
        db.add(Notification(user_id=t.user_id, organisation_id=cy.organisation_id, kind="compliance_approval",
                            title=f"Annual compliance for {cy.year_end:%Y} is ready for your approval",
                            body=f"Please review the accounts, trustees' report and annual return information for {org.name} "
                                 f"(year ended {cy.year_end:%d %b %Y}).",
                            link=f"/app/churches/{org.id}/compliance/{cy.id}"))
    audit.record(db, action="compliance_year.approval_requested", entity_type="compliance_year", entity_id=cy.id,
                 organisation_id=cy.organisation_id, actor_user_id=user.id, after={"revision": cy.revision, "hash": cy.pack_hash},
                 ip=client_ip(request))
    return _out(db, cy, perms, user)


@router.post("/api/compliance-years/{year_id}/withdraw-approval")
def withdraw_approval(year_id: uuid.UUID, request: Request, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> dict:
    cy, perms = _year(db, user, year_id, P.compliance_manage)
    if cy.status not in ("awaiting_approval", "approved"):
        raise HTTPException(409, "There is no approval request to withdraw")
    cy.status, cy.revision, cy.pack_hash = "open", cy.revision + 1, None
    audit.record(db, action="compliance_year.approval_withdrawn", entity_type="compliance_year", entity_id=cy.id,
                 organisation_id=cy.organisation_id, actor_user_id=user.id, after={"revision": cy.revision}, ip=client_ip(request))
    return _out(db, cy, perms, user)


class ApprovalIn(BaseModel):
    decision: Literal["approved", "changes_requested"]
    comment: str | None = Field(None, max_length=2000)
    signed_name: str = Field(min_length=2, max_length=200)
    revision: int


@router.post("/api/compliance-years/{year_id}/approvals", status_code=201)
def record_approval(year_id: uuid.UUID, body: ApprovalIn, request: Request, db: Session = Depends(get_db, scope="function"),
                    user: User = Depends(current_user)) -> dict:
    cy, perms = _year(db, user, year_id, P.application_approve)
    t = db.execute(select(Trustee).where(Trustee.organisation_id == cy.organisation_id, Trustee.user_id == user.id,
                                         Trustee.status == "active")).scalars().first()
    if t is None:
        raise HTTPException(403, "Only the church's trustees can approve")
    if cy.status != "awaiting_approval":
        raise HTTPException(409, "This year is not waiting for approval")
    if body.revision != cy.revision or cy.pack_hash != cs.pack_hash(db, cy):
        raise HTTPException(409, "The year's records have changed since you opened them. Please review them again.")
    if " ".join(body.signed_name.lower().split()) != " ".join(t.full_name.lower().split()):
        raise HTTPException(422, "Type your full name exactly as it appears on your trustee record")
    if body.decision == "changes_requested" and not body.comment:
        raise HTTPException(422, "Say what needs to change")
    db.add(ComplianceApproval(organisation_id=cy.organisation_id, compliance_year_id=cy.id, trustee_id=t.id, user_id=user.id,
                              revision=cy.revision, pack_hash=cy.pack_hash, decision=body.decision, comment=body.comment,
                              signed_name=body.signed_name.strip(), ip=client_ip(request)))
    db.flush()
    audit.record(db, action=f"compliance_year.{body.decision}", entity_type="compliance_year", entity_id=cy.id,
                 organisation_id=cy.organisation_id, actor_user_id=user.id, after={"trustee_id": str(t.id), "revision": cy.revision},
                 ip=client_ip(request))
    st = cs.approvals_status(db, cy)
    if st["met"]:
        cy.status = "approved"
        steps = dict(cy.steps)
        steps["trustee_approval"] = cs._stamp(user.id, note=f"Approved by {st['approved']} of {st['trustees']} trustees")
        cy.steps = steps
        audit.record(db, action="compliance_year.approved_by_trustees", entity_type="compliance_year", entity_id=cy.id,
                     organisation_id=cy.organisation_id, actor_user_id=user.id, after={"approved": st["approved"], "needed": st["needed"]})
    return _out(db, cy, perms, user)


class SubmissionIn(BaseModel):
    submitted_on: date
    reference: str = Field(min_length=3, max_length=120)
    confirm_filed_by_church: bool


@router.post("/api/compliance-years/{year_id}/submission")
def record_submission(year_id: uuid.UUID, body: SubmissionIn, request: Request, db: Session = Depends(get_db, scope="function"),
                      user: User = Depends(current_user)) -> dict:
    cy, perms = _year(db, user, year_id, P.compliance_manage)
    if cy.status != "approved":
        raise HTTPException(409, "The trustees must approve the year before the filing is recorded")
    if not (cy.duties or {}).get("registered"):
        raise HTTPException(409, "No filing is needed while the church is not registered")
    if cy.pack_hash != cs.pack_hash(db, cy):
        raise HTTPException(409, "The year's records changed after approval")
    if not body.confirm_filed_by_church:
        raise HTTPException(422, "Confirm the church filed through the Charity Commission's online service")
    if body.submitted_on > datetime.now(UTC).date() or body.submitted_on <= cy.year_end:
        raise HTTPException(422, "The filing date must be after the year end and not in the future")
    cy.status, cy.submitted_on, cy.submission_reference, cy.submitted_by = "submitted", body.submitted_on, body.reference.strip(), user.id
    steps = dict(cy.steps)
    steps["record_submission"] = cs._stamp(user.id, note=f"Reference {cy.submission_reference}")
    cy.steps = steps
    audit.record(db, action="compliance_year.submission_recorded", entity_type="compliance_year", entity_id=cy.id,
                 organisation_id=cy.organisation_id, actor_user_id=user.id,
                 after={"date": body.submitted_on.isoformat(), "reference": cy.submission_reference,
                        "late": bool(cy.deadline and body.submitted_on > cy.deadline)}, ip=client_ip(request))
    return _out(db, cy, perms, user)


@router.post("/api/compliance-years/{year_id}/archive")
def archive_year(year_id: uuid.UUID, request: Request, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> dict:
    cy, perms = _year(db, user, year_id, P.compliance_manage)
    registered = (cy.duties or {}).get("registered")
    if cy.status != ("submitted" if registered else "approved"):
        raise HTTPException(409, "Record the filing first" if registered and cy.status == "approved" else
                            "The trustees must approve the year before it is archived")
    now = datetime.now(UTC)
    cy.status, cy.archived_at, cy.archived_by = "archived", now, user.id
    nxt_end = cy.year_end + relativedelta(years=1)
    nxt = db.execute(select(ComplianceYear).where(ComplianceYear.organisation_id == cy.organisation_id,
                                                  ComplianceYear.year_end == nxt_end)).scalars().first()
    if nxt is None:
        p = db.get(ChurchProfile, cy.organisation_id)
        nxt = ComplianceYear(organisation_id=cy.organisation_id, year_end=nxt_end, status="open",
                             steps=cs.initial_steps(user.id, note=f"Opened automatically when the year ended {cy.year_end:%d %b %Y} was archived"),
                             registered_at_open=cs.is_registered(p), return_answers={}, opened_by=user.id)
        db.add(nxt)
        db.flush()
        _refresh_duties(db, nxt)
    steps = dict(cy.steps)
    steps["archive"] = cs._stamp(user.id)
    steps["schedule_next"] = cs._stamp(user.id, note=f"Next year ends {nxt_end:%d %b %Y}", next_year_id=str(nxt.id))
    cy.steps = steps
    audit.record(db, action="compliance_year.archived", entity_type="compliance_year", entity_id=cy.id,
                 organisation_id=cy.organisation_id, actor_user_id=user.id, after={"next_year_id": str(nxt.id)}, ip=client_ip(request))
    out = _out(db, cy, perms, user)
    out["next_year_id"] = str(nxt.id)
    return out


# ---------------------------------------------------------------- reminder settings

class SettingsIn(BaseModel):
    recipient_user_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)
    email_reminders: bool = True
    policy_review_months: int | None = Field(None, ge=1, le=12)


def _settings_out(db: Session, org_id: uuid.UUID) -> dict:
    s = db.get(ComplianceSettings, org_id)
    members = db.execute(select(User, Membership.role).join(Membership, Membership.user_id == User.id)
                         .where(Membership.organisation_id == org_id, Membership.status == "active")).all()
    from app.services.reminders import DEFAULT_ROLES
    seen, people = set(), []
    for u, role in members:
        if u.id in seen:
            continue
        seen.add(u.id)
        people.append({"user_id": str(u.id), "name": u.full_name, "role": role})
    return {"recipient_user_ids": s.recipient_user_ids if s else [], "email_reminders": s.email_reminders if s else True,
            "policy_review_months": s.policy_review_months if s else None, "people": people,
            "default_roles": sorted(DEFAULT_ROLES)}


@router.get("/api/churches/{org_id}/compliance/settings")
def get_settings(org_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> dict:
    org, _ = _church(db, user, org_id, P.finance_view)
    return _settings_out(db, org.id)


@router.put("/api/churches/{org_id}/compliance/settings")
def put_settings(org_id: uuid.UUID, body: SettingsIn, request: Request, db: Session = Depends(get_db, scope="function"),
                 user: User = Depends(current_user)) -> dict:
    org, _ = _church(db, user, org_id, P.compliance_manage)
    member_ids = {m for (m,) in db.execute(select(Membership.user_id).where(Membership.organisation_id == org.id,
                                                                            Membership.status == "active")).all()}
    bad = [str(u) for u in body.recipient_user_ids if u not in member_ids]
    if bad:
        raise HTTPException(422, "Reminders can only go to people with access to this church")
    s = db.get(ComplianceSettings, org.id)
    if s is None:
        s = ComplianceSettings(organisation_id=org.id)
        db.add(s)
    s.recipient_user_ids = [str(u) for u in dict.fromkeys(body.recipient_user_ids)]
    s.email_reminders, s.policy_review_months = body.email_reminders, body.policy_review_months
    audit.record(db, action="compliance.settings", entity_type="organisation", entity_id=org.id, organisation_id=org.id,
                 actor_user_id=user.id, after={"recipients": len(s.recipient_user_ids), "email": s.email_reminders,
                                               "policy_review_months": s.policy_review_months}, ip=client_ip(request))
    db.flush()
    return _settings_out(db, org.id)
