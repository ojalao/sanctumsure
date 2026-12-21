"""Denominational portal: consolidated dashboard, bulk import, support assignments, messages and exports."""
import csv
import io
import uuid
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import literal, select
from sqlalchemy.orm import Session

from app.api.deps import client_ip, current_user, get_db
from app.config import get_settings
from app.models import (ChurchProfile, ImportBatch, Invitation, Membership, Notification, OrgMessage, Organisation, OrgType,
                        OutboxMessage, RegistrationApplication, SupportAssignment, User)
from app.security.passwords import new_token, token_digest
from app.security.rbac import CASCADING_ROLES, P, Role, permissions_for
from app.services import audit, billing
from app.services import imports as imp
from app.services.access import require
from app.services.church import dashboard, load_batch
from app.services.documents import key_document_status_from

router = APIRouter(prefix="/api/denominations", tags=["denominations"])
imports_router = APIRouter(prefix="/api/imports", tags=["denominations"])

UNIT_TYPES = {OrgType.denomination, OrgType.region, OrgType.district}
EXCEPTION_ENDS = date(2031, 3, 31)
APP_IN_PREP = {"draft", "awaiting_approval", "approved"}
CHURCH_CONTACT_ROLES = {Role.church_admin.value, Role.church_secretary.value, Role.compliance_officer.value}


def _unit(db: Session, user: User, org_id: uuid.UUID, perm: P) -> tuple[Organisation, set]:
    org, roles = require(db, user.id, org_id, perm)
    if org.type not in UNIT_TYPES:
        raise HTTPException(404, "Not a denominational organisation")
    return org, roles


def _denomination_of(db: Session, org: Organisation) -> Organisation | None:
    o = org
    while o is not None and o.type != OrgType.denomination:
        o = db.get(Organisation, o.parent_id) if o.parent_id else None
    return o


def _church_rows(db: Session, org: Organisation) -> tuple[dict, list[dict]]:
    units = {o.id: o for o in db.scalars(select(Organisation).where(Organisation.path.like(org.path + "%"))).all()}
    churches = [o for o in units.values() if o.type == OrgType.church]
    ids = [c.id for c in churches]
    apps: dict = {}
    if ids:
        for a in db.scalars(select(RegistrationApplication).where(RegistrationApplication.organisation_id.in_(ids))
                            .order_by(RegistrationApplication.created_at)).all():
            apps[a.organisation_id] = a  # latest wins
    support: dict = {}
    if ids:
        for s, u in db.execute(select(SupportAssignment, User).join(User, User.id == SupportAssignment.user_id).where(
                SupportAssignment.organisation_id.in_(ids), SupportAssignment.ended_at.is_(None))).all():
            support[s.organisation_id] = {"user_id": str(u.id), "name": u.full_name, "note": s.note}
    rows = []
    batch = load_batch(db, churches, units)
    churches = [c for c in churches if c.id in batch.profiles]  # a church mid-creation has no profile yet
    for c in churches:
        d = dashboard(db, c, batch=batch)
        p: ChurchProfile = batch.profiles[c.id]
        outcome = d["eligibility"]["outcome"]
        a = apps.get(c.id)
        docs = key_document_status_from(batch.documents.get(c.id, []))
        missing_docs = [k["label"] for k in docs if k["status"] != "verified"]
        parent = units.get(c.parent_id)
        grand = units.get(parent.parent_id) if parent and parent.parent_id in units else None
        if parent is None or parent.id == org.id:
            unit_name = "(directly affiliated)"
        elif parent.type == OrgType.district and grand and grand.id != org.id and grand.type == OrgType.region:
            unit_name = f"{grand.name} / {parent.name}"
        else:
            unit_name = parent.name
        verified_reg = p.registration_status == "registered"
        declared_reg = bool(p.already_registered) and not verified_reg
        rows.append({
            "id": str(c.id), "name": c.name, "unit": unit_name, "progress_percent": d["progress_percent"],
            "eligibility": d["eligibility"]["label"], "eligibility_outcome": outcome,
            "onboarded": bool(p.onboarding_completed_at),
            "eligibility_confirmed": bool(outcome) and outcome != "further_assessment_required",
            "needs_professional_review": outcome == "further_assessment_required",
            "application_in_preparation": bool(a and a.status in APP_IN_PREP),
            "application_submitted": bool(a and a.status == "submitted"),
            "registered": verified_reg or declared_reg,
            "registration_note": "Recorded with charity number and Commission confirmation" if verified_reg
                                 else ("Declared as already registered, not yet confirmed" if declared_reg else None),
            "charity_number": p.charity_number,
            "documents_outstanding": len(missing_docs), "missing_documents": missing_docs,
            "overdue": any(i.get("light") == "red" for i in d["items"]),
            "support": support.get(c.id),
            "has_users": False, "invitation_pending": False,
        })
    if ids:
        with_users = {m for (m,) in db.execute(select(Membership.organisation_id).where(
            Membership.organisation_id.in_(ids), Membership.status == "active")).all()}
        pending = {o for (o,) in db.execute(select(Invitation.organisation_id).where(
            Invitation.organisation_id.in_(ids), Invitation.accepted_at.is_(None), Invitation.revoked_at.is_(None),
            Invitation.expires_at > datetime.now(UTC))).all()}
        for r in rows:
            r["has_users"] = uuid.UUID(r["id"]) in with_users
            r["invitation_pending"] = not r["has_users"] and uuid.UUID(r["id"]) in pending
    return units, rows


STATUS_KEYS = ["onboarded", "eligibility_confirmed", "needs_professional_review", "application_in_preparation",
               "application_submitted", "registered", "overdue"]


@router.get("/{org_id}/dashboard")
def denomination_dashboard(org_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> dict:
    org, roles = _unit(db, user, org_id, P.reports_view)
    _, rows = _church_rows(db, org)
    totals: Counter = Counter()
    by_unit: dict[str, Counter] = {}
    for r in rows:
        for tgt in (totals, by_unit.setdefault(r["unit"], Counter())):
            tgt["total"] += 1
            for k in STATUS_KEYS:
                tgt[k] += int(r[k])
            tgt["documents_outstanding"] += int(r["documents_outstanding"] > 0)
    totals["not_onboarded"] = totals["total"] - totals["onboarded"]
    perms = permissions_for(roles)
    return {"organisation": {"id": str(org.id), "name": org.name, "type": org.type.value},
            "totals": dict(totals), "breakdown": {k: dict(v) for k, v in sorted(by_unit.items())},
            "forecast": forecast(rows),
            "churches": sorted(rows, key=lambda r: (r["progress_percent"], r["name"])),
            "can": {"import": P.bulk_import in perms, "message": P.messages_send in perms,
                    "create_units": P.org_create_child in perms, "assign_support": P.users_manage in perms}}


def forecast(rows: list[dict], today: date | None = None) -> dict:
    """Plain arithmetic, not a prediction: how many churches still need to finish, and the pace needed."""
    today = today or datetime.now(UTC).date()
    remaining = [r for r in rows if not r["registered"] and r["eligibility_outcome"] != "outside_jurisdiction"]
    months = max(1, (EXCEPTION_ENDS.year - today.year) * 12 + EXCEPTION_ENDS.month - today.month)
    return {"exception_ends": EXCEPTION_ENDS.isoformat(), "months_left": months, "not_yet_registered": len(remaining),
            "needed_per_month": round(len(remaining) / months, 1),
            "note": "Counts churches not yet recorded as registered. Not every church will need to register: "
                    "check each church's eligibility result."}


# ----------------------------------------------------------------------------- exports

def _export_rows(rows: list[dict]) -> tuple[list[str], list[list]]:
    head = ["Church", "Region / district", "Progress %", "Eligibility", "Onboarded", "Application in preparation",
            "Application submitted", "Registered", "Registration note", "Charity number", "Key documents outstanding",
            "Needs professional review", "Overdue items", "Support person"]
    yn = lambda b: "Yes" if b else "No"  # noqa: E731
    body = [[r["name"], r["unit"], r["progress_percent"], r["eligibility"] or "Not assessed", yn(r["onboarded"]),
             yn(r["application_in_preparation"]), yn(r["application_submitted"]), yn(r["registered"]),
             r["registration_note"] or "", r["charity_number"] or "", r["documents_outstanding"],
             yn(r["needs_professional_review"]), yn(r["overdue"]), (r["support"] or {}).get("name", "")]
            for r in sorted(rows, key=lambda r: (r["unit"], r["name"]))]
    return head, body


@router.get("/{org_id}/report.{fmt}")
def export_report(org_id: uuid.UUID, fmt: Literal["csv", "xlsx", "pdf"], request: Request,
                  db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> Response:
    """Church register and progress. Contains no trustee personal data."""
    org, _ = _unit(db, user, org_id, P.reports_view)
    _, rows = _church_rows(db, org)
    head, body = _export_rows(rows)
    stamp = datetime.now(UTC).strftime("%Y-%m-%d")
    name = f"{org.name} church registration report {stamp}"
    if fmt == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(head)
        for r in body:
            w.writerow([_csv_safe(c) for c in r])
        data, media = buf.getvalue().encode("utf-8-sig"), "text/csv"
    elif fmt == "xlsx":
        data, media = _xlsx(org, head, body, rows), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:
        data, media = _pdf(org, head, body, rows), "application/pdf"
    audit.record(db, action="report.exported", entity_type="organisation", entity_id=org.id, organisation_id=org.id,
                 actor_user_id=user.id, after={"format": fmt, "churches": len(rows)}, ip=client_ip(request))
    safe = "".join(ch if ch.isalnum() or ch in " -_" else "_" for ch in name)
    return Response(data, media_type=media, headers={"Content-Disposition": f'attachment; filename="{safe}.{fmt}"',
                                                     "Cache-Control": "no-store, private"})


def _csv_safe(v):
    """Stop spreadsheet formula injection from church names typed by others."""
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + v
    return v


def _xlsx(org, head, body, rows) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    ws = wb.active
    ws.title = "Churches"
    ws.append(head)
    for c in ws[1]:
        c.font = Font(bold=True)
    for r in body:
        ws.append([_csv_safe(c) for c in r])
    ws.freeze_panes = "A2"
    for i, w in enumerate([40, 30, 11, 34, 11, 14, 14, 11, 40, 14, 14, 14, 10, 24], 1):
        ws.column_dimensions[ws.cell(1, i).column_letter].width = w
    s = wb.create_sheet("By region")
    s.append(["Region / district", "Churches", "Onboarded", "Applications in preparation", "Submitted", "Registered", "Needs review"])
    for c in s[1]:
        c.font = Font(bold=True)
    agg: dict[str, Counter] = {}
    for r in rows:
        a = agg.setdefault(r["unit"], Counter())
        a["n"] += 1
        for k in ("onboarded", "application_in_preparation", "application_submitted", "registered", "needs_professional_review"):
            a[k] += int(r[k])
    for u, a in sorted(agg.items()):
        s.append([_csv_safe(u), a["n"], a["onboarded"], a["application_in_preparation"], a["application_submitted"],
                  a["registered"], a["needs_professional_review"]])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _pdf(org, head, body, rows) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    st = getSampleStyleSheet()
    small = st["BodyText"].clone("small", fontSize=7, leading=9)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=24, rightMargin=24, topMargin=24, bottomMargin=24,
                            title=f"{org.name}: church registration report")
    f = forecast(rows)
    n = len(rows)
    story = [Paragraph(f"{_esc(org.name)}: church registration report", st["Title"]),
             Paragraph(f"{get_settings().product_name} · {datetime.now(UTC):%d %B %Y} · {n} churches · "
                       f"{sum(r['registered'] for r in rows)} registered · {f['not_yet_registered']} not yet registered, "
                       f"{f['months_left']} months until the church exception ends on 31 March 2031", st["BodyText"]),
             Spacer(1, 8)]
    cols = [0, 1, 2, 3, 4, 5, 6, 7, 10, 13]
    data = [[Paragraph(f"<b>{_esc(head[i])}</b>", small) for i in cols]]
    data += [[Paragraph(_esc(str(r[i])), small) for i in cols] for r in body]
    t = Table(data, repeatRows=1, colWidths=[150, 110, 45, 120, 50, 65, 55, 50, 60, 80])
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.25, colors.grey), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8edf5")),
                           ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story.append(t)
    story.append(Spacer(1, 8))
    story.append(Paragraph("This report contains no trustee personal data. 'Registered' includes churches whose administrators "
                           "declared an existing registration that has not yet been confirmed; see the CSV or Excel export "
                           "for the registration note.", small))
    doc.build(story)
    return buf.getvalue()


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# ----------------------------------------------------------------------------- bulk import

def _batch_out(b: ImportBatch, include_rows: bool = False) -> dict:
    out = {"id": str(b.id), "organisation_id": str(b.organisation_id), "filename": b.filename, "status": b.status,
           "headers": b.headers, "row_count": b.row_count, "suggested_mapping": b.suggested_mapping, "mapping": b.mapping,
           "options": b.options, "result": b.result, "created_at": b.created_at.isoformat() if b.created_at else None,
           "committed_at": b.committed_at.isoformat() if b.committed_at else None,
           "fields": [{"key": k, "label": v[0], "help": v[1]} for k, v in imp.FIELDS.items()]}
    if b.rows is not None:
        out["sample"] = b.rows[:5]
    if b.validation is not None:
        out["summary"] = imp.summary(b.validation)
        if include_rows:
            out["rows"] = b.validation
    return out


@router.get("/{org_id}/imports")
def list_imports(org_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> list[dict]:
    org, _ = _unit(db, user, org_id, P.bulk_import)
    return [_batch_out(b) for b in db.scalars(select(ImportBatch).where(ImportBatch.organisation_id == org.id)
                                               .order_by(ImportBatch.created_at.desc()).limit(50)).all()]


@router.post("/{org_id}/imports", status_code=201)
async def upload_import(org_id: uuid.UUID, request: Request, file: UploadFile = File(...),
                        db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> dict:
    org, _ = _unit(db, user, org_id, P.bulk_import)
    data = await file.read(imp.MAX_BYTES + 1)
    try:
        headers, rows = imp.parse_file(file.filename or "upload", data)
    except imp.ImportFileError as e:
        raise HTTPException(422, str(e)) from e
    mapping, model = imp.suggest_mapping(headers, use_ai=True)
    if model:
        from app.models import AIProcessingLog
        db.add(AIProcessingLog(organisation_id=org.id, provider="configured", model=model, purpose="import_column_matching",
                               input_chars=sum(len(h) for h in headers), redactions={}, outcome="ok"))
    b = ImportBatch(organisation_id=org.id, filename=(file.filename or "upload")[:255], status="mapping", headers=headers,
                    rows=rows, row_count=len(rows), suggested_mapping=mapping,
                    mapping={h: m["field"] for h, m in mapping.items()},
                    options={"create_missing_units": False, "invite_admins": False}, created_by=user.id)
    db.add(b)
    db.flush()
    audit.record(db, action="import.uploaded", entity_type="import_batch", entity_id=b.id, organisation_id=org.id,
                 actor_user_id=user.id, after={"filename": b.filename, "rows": len(rows)}, ip=client_ip(request))
    return _batch_out(b)


def _batch(db: Session, user: User, batch_id: uuid.UUID) -> tuple[ImportBatch, Organisation]:
    b = db.get(ImportBatch, batch_id)
    if b is None:
        raise HTTPException(404, "Not found")
    org, _ = _unit(db, user, b.organisation_id, P.bulk_import)
    return b, org


@imports_router.get("/{batch_id}")
def get_import(batch_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> dict:
    b, _ = _batch(db, user, batch_id)
    return _batch_out(b, include_rows=True)


class MappingIn(BaseModel):
    mapping: dict[str, str | None]
    create_missing_units: bool = False
    invite_admins: bool = False


@imports_router.put("/{batch_id}/mapping")
def set_mapping(batch_id: uuid.UUID, body: MappingIn, request: Request, db: Session = Depends(get_db, scope="function"),
                user: User = Depends(current_user)) -> dict:
    b, org = _batch(db, user, batch_id)
    if b.status not in ("mapping", "validated"):
        raise HTTPException(409, "This import is finished")
    mapping = {h: f for h, f in body.mapping.items() if f and h in b.headers}
    bad = [f for f in mapping.values() if f not in imp.FIELDS]
    if bad:
        raise HTTPException(422, f"Unknown field: {bad[0]}")
    dupes = [f for f in set(mapping.values()) if list(mapping.values()).count(f) > 1]
    if dupes:
        raise HTTPException(422, f"'{imp.FIELDS[dupes[0]][0]}' is matched to more than one column")
    if "name" not in mapping.values():
        raise HTTPException(422, "Choose which column holds the church name")
    b.mapping = mapping
    b.options = {"create_missing_units": body.create_missing_units, "invite_admins": body.invite_admins}
    results = imp.validate(db, org, b.headers, b.rows or [], mapping, b.options)
    b.validation = [r.__dict__ for r in results]
    b.status = "validated"
    audit.record(db, action="import.validated", entity_type="import_batch", entity_id=b.id, organisation_id=org.id,
                 actor_user_id=user.id, after={"mapping": mapping, **imp.summary(b.validation)}, ip=client_ip(request))
    return _batch_out(b, include_rows=True)


class CommitIn(BaseModel):
    # row index -> "create" (as a separate church) or "skip". Required for every possible duplicate.
    duplicate_decisions: dict[int, Literal["create", "skip"]] = Field(default_factory=dict)
    confirm: bool


@imports_router.post("/{batch_id}/commit")
def commit_import(batch_id: uuid.UUID, body: CommitIn, request: Request, db: Session = Depends(get_db, scope="function"),
                  user: User = Depends(current_user)) -> dict:
    b, org = _batch(db, user, batch_id)
    if b.status != "validated":
        raise HTTPException(409, "Check the mapping and validate the file first")
    if not body.confirm:
        raise HTTPException(422, "Confirm that you want to create these churches")
    rows = b.validation or []
    undecided = [r["index"] + 2 for r in rows if r["status"] == "duplicate" and r["index"] not in body.duplicate_decisions]
    if undecided:
        raise HTTPException(422, {"message": "Decide what to do with each possible duplicate (spreadsheet rows)",
                                  "missing": [str(n) for n in undecided[:20]]})
    denom = _denomination_of(db, org)
    to_create = sum(1 for r in rows if r["status"] == "ok" or (r["status"] == "duplicate" and body.duplicate_decisions.get(r["index"]) == "create"))
    billing.require_capacity(org.id, "churches", to_create)
    s = get_settings()
    created, skipped, invited, new_units = [], [], 0, []
    for r in rows:
        if r["status"] == "error" or (r["status"] == "duplicate" and body.duplicate_decisions.get(r["index"]) != "create"):
            skipped.append({"row": r["index"] + 2, "name": r["name"], "reason": "error" if r["status"] == "error" else "possible duplicate"})
            continue
        parent = db.get(Organisation, uuid.UUID(r["unit_id"]))
        if r["create_units"]:
            for spec in r["create_units"]:
                parent, made = imp.find_or_create_unit(db, org, spec, parent, org.is_demo)
                if made:
                    new_units.append(parent.name)
                    audit.record(db, action="organisation.created", entity_type="organisation", entity_id=parent.id,
                                 organisation_id=parent.id, actor_user_id=user.id,
                                 after={"type": parent.type.value, "name": parent.name, "source": f"import:{b.id}"})
        v = r["values"]
        c = Organisation(id=uuid.uuid4(), type=OrgType.church, name=r["name"], parent_id=parent.id, is_demo=org.is_demo)
        db.add(c)
        db.flush()
        prof = ChurchProfile(organisation_id=c.id, legal_name=v.get("legal_name") or r["name"], is_independent=False,
                             denomination_name=denom.name if denom else None)
        for k in ("address_line1", "address_line2", "town", "postcode", "country", "email", "phone", "website",
                  "financial_year_end_day", "financial_year_end_month", "number_of_trustees"):
            if v.get(k) is not None:
                setattr(prof, k, v[k])
        if v.get("estimated_annual_income"):
            prof.estimated_annual_income = v["estimated_annual_income"]
        if v.get("charity_number"):
            # A claim from the denomination's register, not a confirmed registration (shown as "declared").
            prof.charity_number, prof.already_registered = v["charity_number"], True
        db.add(prof)
        audit.record(db, action="organisation.created", entity_type="organisation", entity_id=c.id, organisation_id=c.id,
                     actor_user_id=user.id, after={"type": "church", "name": r["name"], "source": f"import:{b.id}", "row": r["index"] + 2})
        if b.options.get("invite_admins") and v.get("admin_email"):
            raw = new_token()
            db.add(Invitation(organisation_id=c.id, email=v["admin_email"], role=Role.church_admin.value, token_hash=token_digest(raw),
                              invited_by=user.id, expires_at=datetime.now(UTC) + timedelta(days=s.invitation_days)))
            db.add(OutboxMessage(organisation_id=c.id, channel="email", to_address=v["admin_email"], template_key="church_invitation",
                                 subject=f"{org.name} has invited {r['name']} to {s.product_name}",
                                 body=f"{user.full_name} from {org.name} has set up {r['name']} on {s.product_name} to help prepare "
                                      f"for Charity Commission registration. Accept: /accept-invite?token={raw}",
                                 status="queued" if s.is_production else "dev_held"))
            invited += 1
        created.append({"row": r["index"] + 2, "name": r["name"], "id": str(c.id)})
    b.status, b.committed_by, b.committed_at = "imported", user.id, datetime.now(UTC)
    b.result = {"created": len(created), "skipped": len(skipped), "invited": invited, "new_units": sorted(set(new_units)),
                "skipped_rows": skipped[:500], "created_rows": created[:500]}
    b.rows = None  # data minimisation: the raw file contents are not kept once imported
    audit.record(db, action="import.committed", entity_type="import_batch", entity_id=b.id, organisation_id=org.id,
                 actor_user_id=user.id, after={k: v for k, v in b.result.items() if k in ("created", "skipped", "invited", "new_units")},
                 ip=client_ip(request))
    return _batch_out(b, include_rows=True)


@imports_router.post("/{batch_id}/cancel")
def cancel_import(batch_id: uuid.UUID, request: Request, db: Session = Depends(get_db, scope="function"),
                  user: User = Depends(current_user)) -> dict:
    b, org = _batch(db, user, batch_id)
    if b.status == "imported":
        raise HTTPException(409, "This import has already been completed")
    b.status, b.rows = "cancelled", None
    audit.record(db, action="import.cancelled", entity_type="import_batch", entity_id=b.id, organisation_id=org.id,
                 actor_user_id=user.id, ip=client_ip(request))
    return _batch_out(b)


# ----------------------------------------------------------------------------- support people

@router.get("/{org_id}/support-people")
def support_people(org_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> list[dict]:
    """People who can be assigned to help churches: those with a cascading role on this unit or above it."""
    org, _ = _unit(db, user, org_id, P.users_manage)
    return _helpers(db, org)


def _helpers(db: Session, org: Organisation) -> list[dict]:
    ancestors = db.scalars(select(Organisation).where(literal(org.path).like(Organisation.path + "%"))).all() or [org]
    cascading = {r.value for r in CASCADING_ROLES} - {Role.platform_super_admin.value, Role.regulatory_admin.value}
    rows = db.execute(select(Membership, User).join(User, User.id == Membership.user_id).where(
        Membership.organisation_id.in_([o.id for o in ancestors]), Membership.status == "active",
        Membership.role.in_(cascading), User.status == "active")).all()
    seen, out = set(), []
    for m, u in rows:
        if u.id not in seen:
            seen.add(u.id)
            out.append({"user_id": str(u.id), "name": u.full_name, "email": u.email, "role": m.role})
    return sorted(out, key=lambda x: x["name"])


class SupportIn(BaseModel):
    user_id: uuid.UUID | None
    note: str | None = Field(None, max_length=1000)


@router.put("/churches/{church_id}/support")
def assign_support(church_id: uuid.UUID, body: SupportIn, request: Request, db: Session = Depends(get_db, scope="function"),
                   user: User = Depends(current_user)) -> dict:
    church, _ = require(db, user.id, church_id, P.users_manage)
    if church.type != OrgType.church:
        raise HTTPException(404, "Not a church")
    for s in db.scalars(select(SupportAssignment).where(SupportAssignment.organisation_id == church.id,
                                                        SupportAssignment.ended_at.is_(None))).all():
        s.ended_at = datetime.now(UTC)
    person = None
    if body.user_id:
        parent = db.get(Organisation, church.parent_id)
        allowed = {h["user_id"]: h for h in _helpers(db, parent)} if parent else {}
        if str(body.user_id) not in allowed:
            raise HTTPException(422, "Only denominational or regional administrators can be assigned to support a church")
        db.add(SupportAssignment(organisation_id=church.id, user_id=body.user_id, note=body.note, assigned_by=user.id))
        person = allowed[str(body.user_id)]
        db.add(Notification(user_id=body.user_id, organisation_id=church.id, kind="support_assigned",
                            title=f"You have been asked to support {church.name}",
                            body=body.note or f"{user.full_name} assigned you to help {church.name} with registration.",
                            link=f"/app/churches/{church.id}"))
    audit.record(db, action="church.support_assigned", entity_type="organisation", entity_id=church.id, organisation_id=church.id,
                 actor_user_id=user.id, after={"user_id": str(body.user_id) if body.user_id else None}, ip=client_ip(request))
    return {"church_id": str(church.id), "support": {"user_id": person["user_id"], "name": person["name"], "note": body.note} if person else None}


# ----------------------------------------------------------------------------- messages

class MessageIn(BaseModel):
    audience: Literal["all", "not_onboarded", "needs_help", "documents_outstanding", "unit", "selected"]
    unit: str | None = None  # region/district label as shown in the breakdown
    church_ids: list[uuid.UUID] = Field(default_factory=list, max_length=5000)
    subject: str = Field(min_length=3, max_length=200)
    body: str = Field(min_length=3, max_length=5000)
    send_email: bool = False


@router.post("/{org_id}/messages", status_code=201)
def send_message(org_id: uuid.UUID, body: MessageIn, request: Request, db: Session = Depends(get_db, scope="function"),
                 user: User = Depends(current_user)) -> dict:
    org, _ = _unit(db, user, org_id, P.messages_send)
    _, rows = _church_rows(db, org)
    pick = {
        "all": lambda r: True,
        "not_onboarded": lambda r: not r["onboarded"],
        "needs_help": lambda r: r["overdue"] or r["needs_professional_review"] or r["progress_percent"] < 50,
        "documents_outstanding": lambda r: r["documents_outstanding"] > 0,
        "unit": lambda r: r["unit"] == body.unit or r["unit"].startswith(f"{body.unit} / "),
        "selected": lambda r: uuid.UUID(r["id"]) in set(body.church_ids),
    }[body.audience]
    targets = [uuid.UUID(r["id"]) for r in rows if pick(r)]
    if not targets:
        raise HTTPException(422, "No churches match this audience")
    members = db.execute(select(Membership, User).join(User, User.id == Membership.user_id).where(
        Membership.organisation_id.in_(targets), Membership.status == "active", Membership.role.in_(CHURCH_CONTACT_ROLES),
        User.status == "active")).all()
    s = get_settings()
    sent = set()
    for m, u in members:
        if (u.id, m.organisation_id) in sent:
            continue
        sent.add((u.id, m.organisation_id))
        db.add(Notification(user_id=u.id, organisation_id=m.organisation_id, kind="denomination_message",
                            title=f"{org.name}: {body.subject}", body=body.body, link=f"/app/churches/{m.organisation_id}"))
        if body.send_email:
            db.add(OutboxMessage(organisation_id=m.organisation_id, channel="email", to_address=u.email, template_key="denomination_message",
                                 subject=f"{org.name}: {body.subject}", body=body.body, status="queued" if s.is_production else "dev_held"))
    msg = OrgMessage(organisation_id=org.id, audience=body.model_dump(include={"audience", "unit"}) | {"church_count": len(targets)},
                     subject=body.subject, body=body.body, church_count=len(targets), recipient_count=len(sent), sent_by=user.id)
    db.add(msg)
    db.flush()
    audit.record(db, action="message.sent", entity_type="org_message", entity_id=msg.id, organisation_id=org.id, actor_user_id=user.id,
                 after={"audience": body.audience, "churches": len(targets), "recipients": len(sent), "email": body.send_email},
                 ip=client_ip(request))
    no_users = len(targets) - len({o for _, o in sent})
    return {"id": str(msg.id), "churches": len(targets), "recipients": len(sent), "churches_without_users": no_users}


@router.get("/{org_id}/messages")
def list_messages(org_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> list[dict]:
    org, _ = _unit(db, user, org_id, P.messages_send)
    return [{"id": str(m.id), "subject": m.subject, "body": m.body, "audience": m.audience, "churches": m.church_count,
             "recipients": m.recipient_count, "sent_at": m.created_at.isoformat()}
            for m in db.scalars(select(OrgMessage).where(OrgMessage.organisation_id == org.id).order_by(OrgMessage.created_at.desc()).limit(50))]


# ----------------------------------------------------------------------------- invite a church's first administrator

class ChurchInviteIn(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=320)


@router.post("/churches/{church_id}/invite-admin", status_code=201)
def invite_church_admin(church_id: uuid.UUID, body: ChurchInviteIn, request: Request, db: Session = Depends(get_db, scope="function"),
                        user: User = Depends(current_user)) -> dict:
    church, _ = require(db, user.id, church_id, P.users_manage)
    if church.type != OrgType.church:
        raise HTTPException(404, "Not a church")
    s = get_settings()
    raw = new_token()
    inv = Invitation(organisation_id=church.id, email=body.email.lower(), role=Role.church_admin.value, token_hash=token_digest(raw),
                     invited_by=user.id, expires_at=datetime.now(UTC) + timedelta(days=s.invitation_days))
    db.add(inv)
    db.add(OutboxMessage(organisation_id=church.id, channel="email", to_address=body.email.lower(), template_key="church_invitation",
                         subject=f"You have been invited to manage {church.name} on {s.product_name}",
                         body=f"{user.full_name} has invited you to manage {church.name} on {s.product_name}. Accept: /accept-invite?token={raw}",
                         status="queued" if s.is_production else "dev_held"))
    db.flush()
    audit.record(db, action="member.invited", entity_type="invitation", entity_id=inv.id, organisation_id=church.id,
                 actor_user_id=user.id, after={"role": "church_admin"}, ip=client_ip(request))
    out = {"invitation_id": str(inv.id), "email": inv.email}
    if not s.is_production:
        out["dev_token"] = raw
    return out
