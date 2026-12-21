"""Phase 7: customer support tickets.

Anyone in a church, denomination or practice can raise a ticket for an organisation they belong to and
see that organisation's tickets. Platform support administrators see every ticket (but not the church's
other records) and can add internal notes, which the database hides from customers.
"""
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import client_ip, current_user, get_db
from app.api.rules import _platform_perms
from app.db import system_session
from app.models import Membership, Notification, Organisation, OrgType, SupportMessage, SupportTicket, User
from app.security.rbac import P
from app.services import audit
from app.services.access import require

router = APIRouter(prefix="/api/support", tags=["support"])
CATEGORIES = {"account": "Account and sign-in", "billing": "Subscription and billing", "registration": "Registration",
              "documents": "Documents", "compliance": "Annual compliance", "technical": "Something isn't working",
              "data_protection": "Data protection request", "other": "Something else"}
PRIORITIES = ("low", "normal", "high", "urgent")
STATUSES = ("open", "waiting_on_customer", "resolved", "closed")


def _is_support(db: Session, user: User) -> bool:
    return P.support_manage in _platform_perms(db, user)


def _names(db: Session, ids: set) -> dict:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    with system_session() as s:  # show names on a ticket thread even where RLS would hide the user record
        return {u.id: u.full_name for u in s.scalars(select(User).where(User.id.in_(ids))).all()}


def _org_names(ids: set) -> dict:
    with system_session() as s:
        return {o.id: o.name for o in s.scalars(select(Organisation).where(Organisation.id.in_(ids))).all()} if ids else {}


def _ticket_out(t: SupportTicket, names: dict, orgs: dict) -> dict:
    return {"id": str(t.id), "reference": t.reference, "organisation_id": str(t.organisation_id),
            "organisation": orgs.get(t.organisation_id), "subject": t.subject, "category": t.category,
            "category_label": CATEGORIES.get(t.category, t.category), "priority": t.priority, "status": t.status,
            "created_by": names.get(t.created_by), "assigned_to": names.get(t.assigned_to),
            "assigned_to_id": str(t.assigned_to) if t.assigned_to else None,
            "created_at": t.created_at.isoformat(), "last_activity_at": t.last_activity_at.isoformat(),
            "resolved_at": t.resolved_at.isoformat() if t.resolved_at else None}


def _audit(**kw) -> None:
    """Support staff can't write audit rows into a customer's organisation themselves, so ticket audit
    entries are written in the trusted context, after the route's own permission checks."""
    with system_session() as sdb:
        audit.record(sdb, **kw)


def _notify(user_ids: set, t: SupportTicket, title: str, body: str, link: str) -> None:
    if not user_ids:
        return
    with system_session() as s:
        for uid in user_ids:
            s.add(Notification(user_id=uid, organisation_id=t.organisation_id, kind="support", title=title[:200],
                               body=body[:500], link=link))


def _support_team(db: Session) -> set:
    with system_session() as s:
        root = s.scalars(select(Organisation.id).where(Organisation.type == OrgType.platform)).one()
        return set(s.scalars(select(Membership.user_id).where(
            Membership.organisation_id == root, Membership.status == "active",
            Membership.role.in_(["platform_support_admin", "platform_super_admin"]))).all())


@router.get("/categories")
def categories(user: User = Depends(current_user)) -> dict:
    return {"categories": CATEGORIES, "priorities": PRIORITIES, "statuses": STATUSES}


@router.get("/tickets")
def list_tickets(status: str | None = None, organisation_id: uuid.UUID | None = None, db: Session = Depends(get_db, scope="function"),
                 user: User = Depends(current_user)) -> dict:
    support = _is_support(db, user)
    q = select(SupportTicket).order_by(SupportTicket.last_activity_at.desc()).limit(300)
    if organisation_id:
        q = q.where(SupportTicket.organisation_id == organisation_id)
    if status:
        q = q.where(SupportTicket.status == status)
    tickets = db.scalars(q).all()  # RLS: own organisations' tickets, or all for the support team
    names = _names(db, {t.created_by for t in tickets} | {t.assigned_to for t in tickets})
    orgs = _org_names({t.organisation_id for t in tickets})
    return {"is_support": support, "tickets": [_ticket_out(t, names, orgs) for t in tickets]}


class TicketIn(BaseModel):
    organisation_id: uuid.UUID
    subject: str = Field(min_length=4, max_length=200)
    category: str
    priority: str = "normal"
    message: str = Field(min_length=10, max_length=10000)


@router.post("/tickets", status_code=201)
def create_ticket(body: TicketIn, request: Request, db: Session = Depends(get_db, scope="function"),
                  user: User = Depends(current_user)) -> dict:
    require(db, user.id, body.organisation_id, P.org_view)
    if body.category not in CATEGORIES or body.priority not in ("low", "normal", "high"):
        raise HTTPException(422, "Choose a category, and a priority of low, normal or high")
    now = datetime.now(UTC)
    t = SupportTicket(organisation_id=body.organisation_id, created_by=user.id, subject=body.subject.strip(),
                      category=body.category, priority=body.priority, status="open", last_activity_at=now)
    db.add(t)
    db.flush()
    db.add(SupportMessage(ticket_id=t.id, organisation_id=t.organisation_id, author_id=user.id, from_support=False,
                          internal=False, body=body.message.strip()))
    db.flush()
    db.refresh(t)
    _audit(action="support.ticket_created", entity_type="support_ticket", entity_id=t.id,
                 organisation_id=t.organisation_id, actor_user_id=user.id, after={"category": t.category},
                 ip=client_ip(request))
    _notify(_support_team(db), t, f"New support request #{t.reference}: {t.subject}",
            CATEGORIES[t.category], f"/app/support/{t.id}")
    return _ticket_out(t, {user.id: user.full_name}, _org_names({t.organisation_id}))


def _get(db: Session, ticket_id: uuid.UUID) -> SupportTicket:
    t = db.get(SupportTicket, ticket_id)
    if not t:
        raise HTTPException(404, "Ticket not found")
    return t


@router.get("/tickets/{ticket_id}")
def get_ticket(ticket_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> dict:
    t = _get(db, ticket_id)
    support = _is_support(db, user)
    msgs = db.scalars(select(SupportMessage).where(SupportMessage.ticket_id == t.id)
                      .order_by(SupportMessage.created_at)).all()  # RLS drops internal notes for customers
    names = _names(db, {m.author_id for m in msgs} | {t.created_by, t.assigned_to})
    out = _ticket_out(t, names, _org_names({t.organisation_id}))
    out["is_support"] = support
    out["messages"] = [{"id": str(m.id), "author": names.get(m.author_id, "Former user"), "from_support": m.from_support,
                        "internal": m.internal, "body": m.body, "created_at": m.created_at.isoformat()} for m in msgs]
    if support:
        team = _support_team(db)
        out["team"] = [{"id": str(i), "name": n} for i, n in _names(db, team).items()]
    return out


class MessageIn(BaseModel):
    body: str = Field(min_length=2, max_length=10000)
    internal: bool = False


@router.post("/tickets/{ticket_id}/messages", status_code=201)
def add_message(ticket_id: uuid.UUID, body: MessageIn, request: Request, db: Session = Depends(get_db, scope="function"),
                user: User = Depends(current_user)) -> dict:
    t = _get(db, ticket_id)
    support = _is_support(db, user)
    if body.internal and not support:
        raise HTTPException(403, "Only the support team can add internal notes")
    if t.status == "closed":
        raise HTTPException(409, "This ticket is closed. Please raise a new one.")
    now = datetime.now(UTC)
    db.add(SupportMessage(ticket_id=t.id, organisation_id=t.organisation_id, author_id=user.id, from_support=support,
                          internal=body.internal, body=body.body.strip(), created_at=now))
    t.last_activity_at = now
    if not body.internal:
        if support:
            t.status = "waiting_on_customer" if t.status == "open" else t.status
            recipients = {t.created_by} - {None}
            _notify(recipients, t, f"Reply to your support request #{t.reference}", t.subject, f"/app/support/{t.id}")
        else:
            t.status, t.resolved_at = "open", None
            recipients = ({t.assigned_to} - {None}) or _support_team(db)
            _notify(recipients - {user.id}, t, f"Customer replied on #{t.reference}", t.subject, f"/app/support/{t.id}")
    _audit(action="support.message_added", entity_type="support_ticket", entity_id=t.id,
                 organisation_id=t.organisation_id, actor_user_id=user.id, after={"internal": body.internal},
                 ip=client_ip(request))
    db.flush()
    return get_ticket(ticket_id, db, user)


class TicketPatch(BaseModel):
    status: str | None = None
    priority: str | None = None
    assigned_to: uuid.UUID | None = None


@router.patch("/tickets/{ticket_id}")
def update_ticket(ticket_id: uuid.UUID, body: TicketPatch, request: Request, db: Session = Depends(get_db, scope="function"),
                  user: User = Depends(current_user)) -> dict:
    t = _get(db, ticket_id)
    support = _is_support(db, user)
    data = body.model_dump(exclude_unset=True)
    if not support and (set(data) - {"status"} or data.get("status") not in ("resolved", "closed")):
        raise HTTPException(403, "You can mark your request as resolved; the support team handles the rest")
    if "status" in data and data["status"] not in STATUSES:
        raise HTTPException(422, "Unknown status")
    if "priority" in data and data["priority"] not in PRIORITIES:
        raise HTTPException(422, "Unknown priority")
    if "assigned_to" in data and data["assigned_to"] and data["assigned_to"] not in _support_team(db):
        raise HTTPException(422, "Tickets can only be assigned to the support team")
    before = {"status": t.status, "priority": t.priority}
    for k, v in data.items():
        setattr(t, k, v)
    if "status" in data:
        t.resolved_at = datetime.now(UTC) if data["status"] in ("resolved", "closed") else None
    t.last_activity_at = datetime.now(UTC)
    _audit(action="support.ticket_updated", entity_type="support_ticket", entity_id=t.id,
                 organisation_id=t.organisation_id, actor_user_id=user.id, before=before,
                 after={k: str(v) for k, v in data.items()}, ip=client_ip(request))
    db.flush()
    return get_ticket(ticket_id, db, user)


@router.get("/summary")
def summary(db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> dict:
    rows = db.execute(select(SupportTicket.status, func.count()).group_by(SupportTicket.status)).all()
    return {"by_status": dict(rows)}
