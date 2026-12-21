"""Scheduled reminders: annual return deadlines, policy reviews, insurance and document expiry.

Run daily (the worker does this; or ``python -m app.services.reminders``). Offsets come from the
rules engine: ``reminders.default`` for filing deadlines and ``governance.review_cycles`` for
reviews and expiries. Each reminder is sent at most once (reminder_log). If several milestones
have passed since the last run, only the latest is sent, so nobody gets a burst of old reminders.
"""
from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (ComplianceSettings, ComplianceYear, DocumentRecord, GovernancePolicy, InsuranceRecord, Membership,
                        Notification, Organisation, OutboxMessage, ReminderLog, User)
from app.services.rules import RuleSetNotFound, active_rule_set

log = logging.getLogger("sanctumsure.reminders")
DEFAULT_ROLES = {"church_admin", "compliance_officer", "church_secretary"}
FINANCE_ROLES = {"treasurer"}


@dataclass
class Due:
    organisation_id: uuid.UUID
    subject_type: str
    subject_id: uuid.UUID
    due_on: date
    title: str
    link: str
    offsets: list[int]
    finance: bool = False


def _offsets(db: Session, key: str, rule: str, on: date, fallback: list[int]) -> list[int]:
    try:
        return [int(x) for x in active_rule_set(db, key, on).values()[rule]]
    except (RuleSetNotFound, KeyError):
        return fallback


def collect(db: Session, today: date) -> list[Due]:
    out: list[Due] = []
    for cy in db.execute(select(ComplianceYear).where(ComplianceYear.status.in_(["open", "awaiting_approval", "approved"]),
                                                      ComplianceYear.deadline.is_not(None))).scalars():
        out.append(Due(cy.organisation_id, "compliance_year", cy.id, cy.deadline,
                       f"Annual return and accounts for the year ended {cy.year_end:%d %b %Y}",
                       f"/app/churches/{cy.organisation_id}/compliance/{cy.id}",
                       _offsets(db, "reminders.default", "offsets_days", cy.year_end, [90, 60, 30, 14, 0, -7]), finance=True))
    rev = _offsets(db, "governance.review_cycles", "review_reminder_offsets_days", today, [60, 30, 0, -14])
    for p in db.execute(select(GovernancePolicy).where(GovernancePolicy.status == "adopted", GovernancePolicy.review_due.is_not(None))).scalars():
        out.append(Due(p.organisation_id, "policy_review", p.id, p.review_due, f"Review of the {p.title}",
                       f"/app/churches/{p.organisation_id}/governance", rev))
    for i in db.execute(select(InsuranceRecord)).scalars():
        out.append(Due(i.organisation_id, "insurance_expiry", i.id, i.expires_on, f"{i.cover_type} insurance renewal",
                       f"/app/churches/{i.organisation_id}/governance", rev, finance=True))
    for d in db.execute(select(DocumentRecord).where(DocumentRecord.expiry_date.is_not(None), DocumentRecord.archived_at.is_(None))).scalars():
        out.append(Due(d.organisation_id, "document_expiry", d.id, d.expiry_date, f"Expiry of {d.name}",
                       f"/app/churches/{d.organisation_id}/documents/{d.id}", rev))
    return out


def milestone(due_on: date, offsets: list[int], today: date) -> int | None:
    """The latest reminder milestone that has been reached today, or None."""
    reached = [o for o in offsets if (due_on - today).days <= o]
    return min(reached) if reached else None


def recipients(db: Session, org_id: uuid.UUID, finance: bool) -> list[User]:
    s = db.get(ComplianceSettings, org_id)
    ms = db.execute(select(Membership, User).join(User, User.id == Membership.user_id)
                    .where(Membership.organisation_id == org_id, Membership.status == "active")).all()
    active = {u.id: u for m, u in ms if str(u.status.value if hasattr(u.status, "value") else u.status) == "active"}
    if s and s.recipient_user_ids:
        return [active[uuid.UUID(x)] for x in s.recipient_user_ids if uuid.UUID(x) in active]
    roles = DEFAULT_ROLES | (FINANCE_ROLES if finance else set())
    seen: dict[uuid.UUID, User] = {}
    for m, u in ms:
        if m.role in roles and u.id in active:
            seen[u.id] = u
    return list(seen.values())


def wording(title: str, due_on: date, offset: int) -> tuple[str, str]:
    if offset > 0:
        return f"Due in {offset} days: {title}", f"{title} is due on {due_on:%d %B %Y}."
    if offset == 0:
        return f"Due today: {title}", f"{title} is due today ({due_on:%d %B %Y})."
    return f"Overdue: {title}", f"{title} was due on {due_on:%d %B %Y} and is not yet complete."


def run(db: Session, today: date | None = None) -> int:
    """Send due reminders. Must run in the system context (it serves every church)."""
    today = today or datetime.now(UTC).date()
    sent = 0
    for d in collect(db, today):
        off = milestone(d.due_on, d.offsets, today)
        if off is None:
            continue
        if db.execute(select(ReminderLog.id).where(ReminderLog.subject_type == d.subject_type, ReminderLog.subject_id == d.subject_id,
                                                   ReminderLog.due_on == d.due_on, ReminderLog.offset_days == off)).first():
            continue
        people = recipients(db, d.organisation_id, d.finance)
        org = db.get(Organisation, d.organisation_id)
        subject, body = wording(d.title, d.due_on, off)
        s = db.get(ComplianceSettings, d.organisation_id)
        try:
            with db.begin_nested():
                db.add(ReminderLog(organisation_id=d.organisation_id, subject_type=d.subject_type, subject_id=d.subject_id,
                                   due_on=d.due_on, offset_days=off, recipients=len(people)))
                for u in people:
                    db.add(Notification(user_id=u.id, organisation_id=d.organisation_id, kind=f"reminder.{d.subject_type}",
                                        title=subject, body=f"{org.name}: {body}", link=d.link))
                    if s is None or s.email_reminders:
                        db.add(OutboxMessage(organisation_id=d.organisation_id, channel="email", to_address=u.email,
                                             template_key=f"reminder_{d.subject_type}", subject=f"{org.name}: {subject}",
                                             body=f"{body}\n\nOpen SanctumSure to see what is outstanding."))
        except IntegrityError:  # another worker sent it first
            continue
        sent += 1
    return sent


def main() -> None:
    from app.db import system_session
    logging.basicConfig(level=logging.INFO)
    with system_session() as db:
        n = run(db)
    log.info("Sent %s reminder(s)", n)


if __name__ == "__main__":
    main()
