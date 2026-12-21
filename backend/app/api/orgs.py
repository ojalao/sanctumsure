import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import client_ip, current_user, get_db
from app.api.schemas import InviteIn, MemberOut, MembershipPatchIn, OrgCreateIn, OrgOut
from app.config import get_settings
from app.models import (ALLOWED_PARENTS, AuditLog, ChurchProfile, Invitation, LoginEvent, Membership, Organisation,
                        OrgType, OutboxMessage, User)
from app.security.passwords import new_token, token_digest
from app.security.rbac import CASCADING_ROLES, GRANTABLE_BY, P, Role
from app.services import audit, billing
from app.services.access import require, roles_for

router = APIRouter(prefix="/api/orgs", tags=["organisations"])


@router.get("", response_model=list[OrgOut])
def list_orgs(type: OrgType | None = None, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)):
    """All organisations the user can see (RLS decides), optionally filtered by type."""
    q = select(Organisation).order_by(Organisation.path)
    if type:
        q = q.where(Organisation.type == type)
    return db.scalars(q).all()


@router.get("/{org_id}", response_model=OrgOut)
def get_org(org_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)):
    org, _ = require(db, user.id, org_id, P.org_view)
    return org


@router.get("/{org_id}/children", response_model=list[OrgOut])
def children(org_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)):
    org, _ = require(db, user.id, org_id, P.org_view)
    return db.scalars(select(Organisation).where(Organisation.path.like(org.path + "%"), Organisation.id != org.id)
                      .order_by(Organisation.path)).all()


@router.post("/{org_id}/children", response_model=OrgOut, status_code=201)
def create_child(org_id: uuid.UUID, body: OrgCreateIn, request: Request, db: Session = Depends(get_db, scope="function"),
                 user: User = Depends(current_user)):
    parent, _ = require(db, user.id, org_id, P.org_create_child)
    child_type = OrgType(body.type)
    if parent.type not in ALLOWED_PARENTS[child_type]:
        raise HTTPException(422, f"A {child_type.value} cannot be created under a {parent.type.value}")
    if child_type == OrgType.church:
        billing.require_capacity(parent.id, "churches")
    child = Organisation(type=child_type, name=body.name, parent_id=parent.id, is_demo=parent.is_demo)
    db.add(child)
    db.flush()
    if child_type == OrgType.church:
        db.add(ChurchProfile(organisation_id=child.id, legal_name=body.name, is_independent=False))
    audit.record(db, action="organisation.created", entity_type="organisation", entity_id=child.id,
                 organisation_id=child.id, actor_user_id=user.id, after={"type": child_type.value, "name": body.name,
                                                                          "parent_id": str(parent.id)},
                 ip=client_ip(request))
    db.flush()
    db.refresh(child)
    return child


@router.get("/{org_id}/members", response_model=list[MemberOut])
def members(org_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)):
    require(db, user.id, org_id, P.users_view)
    rows = db.execute(select(Membership, User).join(User, User.id == Membership.user_id)
                      .where(Membership.organisation_id == org_id).order_by(User.full_name)).all()
    return [MemberOut(membership_id=m.id, user_id=u.id, full_name=u.full_name, email=u.email, role=m.role,
                      status=m.status, expires_at=m.expires_at) for m, u in rows]


def _check_grant(actor_roles: set[Role], role: Role) -> None:
    allowed: set[Role] = set()
    for r in actor_roles:
        allowed |= GRANTABLE_BY.get(r, set())
    if role not in allowed:
        raise HTTPException(403, f"You cannot grant the role {role.value}")


@router.post("/{org_id}/invitations", status_code=201)
def invite(org_id: uuid.UUID, body: InviteIn, request: Request, db: Session = Depends(get_db, scope="function"),
           user: User = Depends(current_user)) -> dict:
    org, roles = require(db, user.id, org_id, P.users_manage)
    try:
        role = Role(body.role)
    except ValueError:
        raise HTTPException(422, "Unknown role") from None
    _check_grant(roles, role)
    billing.require_capacity(org.id, "users")
    raw = new_token()
    inv = Invitation(organisation_id=org.id, email=body.email, role=role.value, token_hash=token_digest(raw),
                     invited_by=user.id, access_expires_at=body.expires_at,
                     expires_at=datetime.now(UTC) + timedelta(days=get_settings().invitation_days))
    db.add(inv)
    s = get_settings()
    db.add(OutboxMessage(organisation_id=org.id, channel="email", to_address=body.email, template_key="invitation",
                         subject=f"You have been invited to {org.name} on {s.product_name}",
                         body=f"{user.full_name} has invited you to join {org.name} as {role.value}. "
                              f"Accept: /accept-invite?token={raw}",
                         status="queued" if s.is_production else "dev_held"))
    db.flush()
    audit.record(db, action="invitation.created", entity_type="invitation", entity_id=inv.id, organisation_id=org.id,
                 actor_user_id=user.id, after={"email": body.email, "role": role.value}, ip=client_ip(request))
    out = {"id": str(inv.id), "email": body.email, "role": role.value, "expires_at": inv.expires_at.isoformat()}
    if not s.is_production:
        out["dev_token"] = raw  # Development convenience only; never returned in production.
    return out


@router.patch("/{org_id}/members/{membership_id}", response_model=MemberOut)
def update_member(org_id: uuid.UUID, membership_id: uuid.UUID, body: MembershipPatchIn, request: Request,
                  db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)):
    _, roles = require(db, user.id, org_id, P.users_manage)
    m = db.get(Membership, membership_id)
    if not m or m.organisation_id != org_id:
        raise HTTPException(404, "Member not found")
    if m.user_id == user.id and body.status in {"suspended", "revoked"}:
        raise HTTPException(422, "You cannot suspend or revoke your own access")
    before = {"role": m.role, "status": m.status}
    _check_grant(roles, Role(m.role))
    if body.role:
        new_role = Role(body.role)
        _check_grant(roles, new_role)
        m.role = new_role.value
        m.cascades = new_role in CASCADING_ROLES
    if body.status:
        m.status = body.status
    audit.record(db, action="membership.updated", entity_type="membership", entity_id=m.id, organisation_id=org_id,
                 actor_user_id=user.id, before=before, after={"role": m.role, "status": m.status},
                 ip=client_ip(request))
    u = db.get(User, m.user_id)
    return MemberOut(membership_id=m.id, user_id=u.id, full_name=u.full_name, email=u.email, role=m.role,
                     status=m.status, expires_at=m.expires_at)


@router.get("/{org_id}/audit")
def audit_trail(org_id: uuid.UUID, limit: int = 100, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)):
    require(db, user.id, org_id, P.audit_view)
    rows = db.scalars(select(AuditLog).where(AuditLog.organisation_id == org_id)
                      .order_by(AuditLog.created_at.desc()).limit(min(limit, 500))).all()
    names = {u.id: u.full_name for u in db.scalars(select(User).where(User.id.in_({r.actor_user_id for r in rows if r.actor_user_id})))}
    return [{"id": str(r.id), "at": r.created_at.isoformat(), "action": r.action, "entity_type": r.entity_type,
             "entity_id": r.entity_id, "actor": names.get(r.actor_user_id, "System"), "before": r.before,
             "after": r.after} for r in rows]


@router.get("/{org_id}/members/{user_id}/logins")
def login_history(org_id: uuid.UUID, user_id: uuid.UUID, db: Session = Depends(get_db, scope="function"),
                  user: User = Depends(current_user)):
    require(db, user.id, org_id, P.users_manage)
    if not db.scalars(select(Membership).where(Membership.organisation_id == org_id, Membership.user_id == user_id)).first():
        raise HTTPException(404, "Member not found")
    rows = db.scalars(select(LoginEvent).where(LoginEvent.user_id == user_id)
                      .order_by(LoginEvent.created_at.desc()).limit(50)).all()
    return [{"at": r.created_at.isoformat(), "success": r.success, "reason": r.reason, "ip": str(r.ip) if r.ip else None}
            for r in rows]


@router.get("/{org_id}/my-permissions")
def my_permissions(org_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> dict:
    from app.security.rbac import permissions_for
    org = db.get(Organisation, org_id)
    if not org:
        raise HTTPException(404, "Organisation not found")
    roles = roles_for(db, user.id, org)
    return {"roles": sorted(r.value for r in roles), "permissions": sorted(p.value for p in permissions_for(roles))}
