"""Load-test data: one large demonstration denomination for performance testing.

    python -m app.seed.load_test --churches 3000 --regions 10

Every record is flagged is_demo and named "(Load test)". Run only against a test or staging
database, never production. The admin login is load.admin@demo.sanctumsure.example.
"""
import argparse
import random
import time
from datetime import UTC, date, datetime

from sqlalchemy import select

from app.db import system_session
from app.models import ChurchProfile, FinancialYear, Organisation, OrgType, Trustee
from app.seed.seed import _member, _org, _user
from app.services.auth import platform_root


def run(churches: int, regions: int, seed: int = 7) -> dict:
    rnd = random.Random(seed)
    t0 = time.perf_counter()
    with system_session() as db:
        root = platform_root(db)
        denom = _org(db, OrgType.denomination, "Load Test Baptist Union (Load test)", root)
        admin = _user(db, "load.admin@demo.sanctumsure.example", "Load Test Denomination Admin")
        _member(db, admin, denom, "denomination_admin", cascades=True)
        existing = db.scalars(select(Organisation.id).where(Organisation.path.like(denom.path + "%"),
                                                            Organisation.type == OrgType.church)).all()
        need = max(0, churches - len(existing))
        units = [_org(db, OrgType.region, f"Region {i + 1} (Load test)", denom) for i in range(regions)]
        for n in range(need):
            region = units[n % regions]
            c = Organisation(type=OrgType.church, name=f"Church {len(existing) + n + 1:05d} (Load test)",
                             parent_id=region.id, is_demo=True)
            db.add(c)
            db.flush()
            income = rnd.choice([3000, 12000, 48000, 95000, 140000])
            done = rnd.random() < 0.6
            db.add(ChurchProfile(organisation_id=c.id, legal_name=c.name, country="england", is_independent=False,
                                 denomination_name="Baptist Union of Great Britain", denomination_body_key="baptist_union_gb",
                                 affiliation_condition="public_worship", legal_structure="unincorporated_association",
                                 wholly_or_mainly_religion=True, separate_charity="yes", already_registered=False,
                                 estimated_annual_income=income, financial_year_end_month=12, financial_year_end_day=31,
                                 number_of_trustees=5, onboarding_step=12 if done else rnd.randint(1, 11),
                                 onboarding_completed_at=datetime.now(UTC) if done else None))
            db.add(FinancialYear(organisation_id=c.id, year_end=date(2025, 12, 31), gross_income=income))
            for t in range(rnd.randint(0, 5)):
                db.add(Trustee(organisation_id=c.id, full_name=f"Trustee {t + 1}", trustee_role="Trustee",
                               country_of_residence="United Kingdom", appointment_date=date(2020, 1, 1)))
            if n % 500 == 499:
                db.commit()
    return {"churches_added": need, "seconds": round(time.perf_counter() - t0, 1)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--churches", type=int, default=3000)
    ap.add_argument("--regions", type=int, default=10)
    a = ap.parse_args()
    print(run(a.churches, a.regions))
