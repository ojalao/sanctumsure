"""Loading active, approved rule sets by key and effective date."""
from datetime import date

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app.engines.eligibility import RuleValue
from app.models import RegulatoryRuleSet


class RuleSetNotFound(Exception):
    pass


def active_rule_set(db: Session, key: str, on: date) -> RegulatoryRuleSet:
    rs = db.scalars(
        select(RegulatoryRuleSet).options(selectinload(RegulatoryRuleSet.rules))
        .where(RegulatoryRuleSet.key == key, RegulatoryRuleSet.status == "active",
               RegulatoryRuleSet.approved_at.is_not(None), RegulatoryRuleSet.effective_from <= on,
               or_(RegulatoryRuleSet.effective_to.is_(None), RegulatoryRuleSet.effective_to >= on))
        .order_by(RegulatoryRuleSet.effective_from.desc(), RegulatoryRuleSet.version.desc())
    ).first()
    if not rs:
        raise RuleSetNotFound(f"No active approved rule set '{key}' for {on.isoformat()}")
    return rs


def as_rule_values(rs: RegulatoryRuleSet) -> dict[str, RuleValue]:
    return {r.key: RuleValue(r.value, r.citation_title, r.citation_url, r.classification) for r in rs.rules}


def accounts_key_for(structure: str | None) -> str:
    return {"cio": "accounts.england_wales.cio", "charitable_company": "accounts.england_wales.charitable_company"}.get(
        structure or "", "accounts.england_wales.unincorporated")
