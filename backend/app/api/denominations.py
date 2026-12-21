import uuid
from collections import Counter

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import current_user, get_db
from app.models import ChurchProfile, Organisation, OrgType, User
from app.security.rbac import P
from app.services.access import require
from app.services.church import dashboard

router = APIRouter(prefix="/api/denominations", tags=["denominations"])


@router.get("/{org_id}/dashboard")
def denomination_dashboard(org_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), user: User = Depends(current_user)) -> dict:
    org, _ = require(db, user.id, org_id, P.reports_view)
    if org.type not in {OrgType.denomination, OrgType.region, OrgType.district}:
        raise HTTPException(404, "Not a denominational organisation")
    units = {o.id: o for o in db.scalars(select(Organisation).where(Organisation.path.like(org.path + "%"))).all()}
    churches = [o for o in units.values() if o.type == OrgType.church]
    totals: Counter = Counter()
    by_unit: dict[str, Counter] = {}
    rows = []
    for c in churches:
        d = dashboard(db, c)
        p: ChurchProfile = db.get(ChurchProfile, c.id)
        onboarded = bool(p.onboarding_completed_at)
        outcome = d["eligibility"]["outcome"]
        status = {
            "onboarded": onboarded,
            "eligibility_confirmed": bool(outcome) and outcome != "further_assessment_required",
            "needs_professional_review": outcome == "further_assessment_required",
            "registered": p.registration_status == "registered" or bool(p.already_registered),
            "overdue": any(i["light"] == "red" for i in d["items"]),
        }
        totals["total"] += 1
        for k, v in status.items():
            totals[k] += int(v)
        # Region / district breakdown: nearest non-church ancestor below this org.
        parent = units.get(c.parent_id)
        unit_name = parent.name if parent and parent.id != org.id else "(directly affiliated)"
        by_unit.setdefault(unit_name, Counter())
        by_unit[unit_name]["total"] += 1
        for k, v in status.items():
            by_unit[unit_name][k] += int(v)
        rows.append({"id": str(c.id), "name": c.name, "unit": unit_name, "progress_percent": d["progress_percent"],
                     "eligibility": d["eligibility"]["label"], **status})
    totals["not_onboarded"] = totals["total"] - totals["onboarded"]
    return {"organisation": {"id": str(org.id), "name": org.name, "type": org.type.value},
            "totals": dict(totals), "breakdown": {k: dict(v) for k, v in sorted(by_unit.items())},
            "churches": sorted(rows, key=lambda r: (r["progress_percent"], r["name"]))}
