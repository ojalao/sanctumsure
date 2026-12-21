"""In-app notifications for the signed-in user. Row-level security limits every query to the
user's own notifications."""
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import current_user, get_db
from app.models import Notification, Organisation, User

router = APIRouter(tags=["notifications"])


@router.get("/api/me/notifications")
def my_notifications(unread_only: bool = False, limit: int = 50, db: Session = Depends(get_db, scope="function"),
                     user: User = Depends(current_user)) -> dict:
    q = select(Notification).where(Notification.user_id == user.id)
    if unread_only:
        q = q.where(Notification.read_at.is_(None))
    rows = db.execute(q.order_by(Notification.created_at.desc()).limit(max(1, min(limit, 200)))).scalars().all()
    unread = db.execute(select(func.count()).select_from(Notification).where(Notification.user_id == user.id,
                                                                             Notification.read_at.is_(None))).scalar_one()
    names = {}
    for n in rows:
        if n.organisation_id and n.organisation_id not in names:
            o = db.get(Organisation, n.organisation_id)
            names[n.organisation_id] = o.name if o else None
    return {"unread": unread, "items": [{"id": str(n.id), "kind": n.kind, "title": n.title, "body": n.body, "link": n.link,
                                         "organisation": names.get(n.organisation_id), "created_at": n.created_at.isoformat(),
                                         "read": n.read_at is not None} for n in rows]}


@router.post("/api/me/notifications/{notification_id}/read")
def mark_read(notification_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> dict:
    n = db.get(Notification, notification_id)
    if n is None or n.user_id != user.id:
        raise HTTPException(404, "Not found")
    n.read_at = n.read_at or datetime.now(UTC)
    return {"ok": True}


@router.post("/api/me/notifications/read-all")
def mark_all_read(db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> dict:
    now = datetime.now(UTC)
    rows = db.execute(select(Notification).where(Notification.user_id == user.id, Notification.read_at.is_(None))).scalars().all()
    for n in rows:
        n.read_at = now
    return {"marked": len(rows)}
