"""Resolve a user's roles and permissions for an organisation.

Visibility is enforced by RLS. This adds *what the user may do*.
"""
import uuid
from datetime import UTC, datetime

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Membership, Organisation
from app.security.rbac import P, Role, permissions_for


def roles_for(db: Session, user_id: uuid.UUID, org: Organisation) -> set[Role]:
    now = datetime.now(UTC)
    rows = db.execute(
        select(Membership.role, Membership.cascades, Organisation.path, Membership.organisation_id, Membership.expires_at)
        .join(Organisation, Organisation.id == Membership.organisation_id)
        .where(Membership.user_id == user_id, Membership.status == "active")
    ).all()
    out: set[Role] = set()
    for role, cascades, path, org_id, expires in rows:
        if expires and expires <= now:
            continue
        if org_id == org.id or (cascades and org.path.startswith(path)):
            out.add(Role(role))
    return out


def get_org_or_404(db: Session, org_id: uuid.UUID) -> Organisation:
    org = db.get(Organisation, org_id)
    if not org:  # Invisible under RLS looks identical to non-existent: no tenant enumeration.
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation not found")
    return org


def require(db: Session, user_id: uuid.UUID, org_id: uuid.UUID, perm: P) -> tuple[Organisation, set[Role]]:
    org = get_org_or_404(db, org_id)
    roles = roles_for(db, user_id, org)
    if perm not in permissions_for(roles):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You do not have permission to do this")
    return org, roles
