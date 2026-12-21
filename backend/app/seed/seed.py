"""Seed the platform root, approved initial rule sets and (optionally) demo data.

    python -m app.seed.seed            # platform root + rules
    python -m app.seed.seed --demo     # plus clearly marked demonstration organisations
"""
import argparse
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select

from app.db import system_session
from app.models import (ChurchProfile, FinancialYear, Membership, Organisation, OrgType, Plan, RegulatoryRule,
                        RegulatoryRuleSet, Subscription, Trustee, User)
from app.security.passwords import hash_password
from app.seed.rules import ALL_RULE_SETS
from app.services.billing import seed_plans, start_trial
from app.services.regulatory import seed_knowledge

DEMO_PASSWORD = "Demo-Password-2026!"


def seed_rules(db) -> int:
    n = 0
    for spec in ALL_RULE_SETS:
        if db.scalars(select(RegulatoryRuleSet).where(RegulatoryRuleSet.key == spec["key"],
                                                      RegulatoryRuleSet.version == spec["version"])).first():
            continue
        rs = RegulatoryRuleSet(key=spec["key"], version=spec["version"], title=spec["title"],
                               jurisdiction=spec["jurisdiction"], effective_from=spec["effective_from"],
                               effective_to=spec["effective_to"], status="active",
                               change_summary=spec["change_summary"] + " Seeded; requires regulatory administrator review before production use.",
                               approved_at=datetime.now(UTC))
        rs.rules = [RegulatoryRule(**r) for r in spec["rules"]]
        db.add(rs)
        n += 1
    return n


def seed_platform(db) -> Organisation:
    root = db.scalars(select(Organisation).where(Organisation.type == OrgType.platform)).first()
    if not root:
        root = Organisation(type=OrgType.platform, name="SanctumSure Platform")
        db.add(root)
        db.flush()
    return root


def _user(db, email, name, demo=True):
    u = db.scalars(select(User).where(User.email == email)).first()
    if not u:
        u = User(email=email, full_name=name, password_hash=hash_password(DEMO_PASSWORD), is_demo=demo)
        db.add(u)
        db.flush()
    return u


def _member(db, user, org, role, cascades=False):
    if not db.scalars(select(Membership).where(Membership.user_id == user.id, Membership.organisation_id == org.id,
                                               Membership.role == role)).first():
        db.add(Membership(user_id=user.id, organisation_id=org.id, role=role, cascades=cascades))


def _org(db, type_, name, parent, demo=True):
    o = db.scalars(select(Organisation).where(Organisation.name == name, Organisation.parent_id == parent.id)).first()
    if not o:
        o = Organisation(type=type_, name=name, parent_id=parent.id, is_demo=demo)
        db.add(o)
        db.flush()
    return o


def seed_demo(db, root) -> None:
    """Demonstration data. Every record is flagged is_demo and uses example.org addresses."""
    admin = _user(db, "platform.admin@demo.sanctumsure.example", "Demo Platform Admin")
    _member(db, admin, root, "platform_super_admin", cascades=True)
    reg1 = _user(db, "rules.one@demo.sanctumsure.example", "Demo Regulatory Admin One")
    reg2 = _user(db, "rules.two@demo.sanctumsure.example", "Demo Regulatory Admin Two")
    _member(db, reg1, root, "regulatory_admin")
    _member(db, reg2, root, "regulatory_admin")

    denom = _org(db, OrgType.denomination, "Demo Baptist Association", root)
    north = _org(db, OrgType.region, "Northern Region (Demo)", denom)
    south = _org(db, OrgType.region, "Southern Region (Demo)", denom)
    dadmin = _user(db, "denomination.admin@demo.sanctumsure.example", "Demo Denomination Admin")
    _member(db, dadmin, denom, "denomination_admin", cascades=True)

    churches = [
        (north, "Grace Baptist Church, Demo Town", "baptist_union_gb", 64000, "unincorporated_association", True),
        (north, "Hope Baptist Fellowship (Demo)", "baptist_union_gb", 142000, "unincorporated_association", False),
        (south, "Riverside Baptist Chapel (Demo)", "baptist_union_gb", 3800, "trust", False),
    ]
    for parent, name, body, income, structure, main in churches:
        c = _org(db, OrgType.church, name, parent)
        p = db.get(ChurchProfile, c.id)
        if not p:
            db.add(ChurchProfile(organisation_id=c.id, legal_name=name, country="england", is_independent=False,
                                 denomination_name="Baptist Union of Great Britain", denomination_body_key=body,
                                 affiliation_condition="public_worship", legal_structure=structure,
                                 wholly_or_mainly_religion=True, separate_charity="yes", already_registered=False,
                                 estimated_annual_income=income, financial_year_end_month=12,
                                 financial_year_end_day=31, number_of_trustees=5, address_line1="1 Example Street",
                                 town="Demo Town", postcode="ZZ1 1ZZ", email="office@church.example.org",
                                 onboarding_step=12 if main else 3,
                                 onboarding_completed_at=datetime.now(UTC) if main else None))
        if main:
            cadmin = _user(db, "church.admin@demo.sanctumsure.example", "Demo Church Administrator")
            _member(db, cadmin, c, "church_admin")
            for y, inc in [(2023, 58000), (2024, 61000), (2025, 64000)]:
                if not db.scalars(select(FinancialYear).where(FinancialYear.organisation_id == c.id,
                                                              FinancialYear.year_end == date(y, 12, 31))).first():
                    db.add(FinancialYear(organisation_id=c.id, year_end=date(y, 12, 31), gross_income=inc))
            if not db.scalars(select(Trustee).where(Trustee.organisation_id == c.id)).first():
                for i, nm in enumerate(["Adaeze Demo", "Ben Example", "Carys Sample", "Dev Placeholder", "Esther Test"]):
                    db.add(Trustee(organisation_id=c.id, full_name=nm, trustee_role="Chair" if i == 0 else "Trustee",
                                   email=f"trustee{i + 1}@church.example.org", country_of_residence="United Kingdom",
                                   appointment_date=date(2019 + i % 3, 1, 15)))

    indep = _org(db, OrgType.church, "New Life Community Church (Demo)", root)
    if not db.get(ChurchProfile, indep.id):
        db.add(ChurchProfile(organisation_id=indep.id, legal_name=indep.name, is_independent=True,
                             denomination_body_key="independent", country="england"))
    iadmin = _user(db, "independent.admin@demo.sanctumsure.example", "Demo Independent Church Admin")
    _member(db, iadmin, indep, "church_admin")

    # Demonstration subscriptions: the denomination pays by invoice; the independent church is on a trial.
    support = _user(db, "support@demo.sanctumsure.example", "Demo Support Admin")
    _member(db, support, root, "platform_support_admin")
    db.flush()
    now = datetime.now(UTC)
    if not db.scalars(select(Subscription).where(Subscription.organisation_id == denom.id)).first():
        plan = db.scalars(select(Plan).where(Plan.code == "denomination")).one()
        db.add(Subscription(organisation_id=denom.id, plan_id=plan.id, interval="year", status="active",
                            billing_method="manual", current_period_end=now + timedelta(days=300),
                            cancel_at_period_end=False, notes="Demonstration subscription"))
    if not db.scalars(select(Subscription).where(Subscription.organisation_id == indep.id)).first():
        start_trial(db, indep.id, "starter", now - timedelta(days=12))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", action="store_true")
    a = ap.parse_args()
    with system_session() as db:
        root = seed_platform(db)
        n = seed_rules(db)
        k = seed_knowledge(db)
        seed_plans(db)
        if a.demo:
            seed_demo(db, root)
    print(f"Seeded platform root, {n} new rule sets and {k} knowledge entries" + (" plus demo data" if a.demo else ""))
    if a.demo:
        print(f"Demo users share the password: {DEMO_PASSWORD}")


if __name__ == "__main__":
    main()
