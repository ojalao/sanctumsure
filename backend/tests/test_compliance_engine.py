from datetime import date
from decimal import Decimal

import pytest

from app.engines.compliance import annual_duties, filing_deadline, reminder_dates
from app.engines.ruleview import plain_values_from_seed
from app.seed.rules import ACCOUNT_SETS


def rules(key, version):
    rs = next(s for s in ACCOUNT_SETS if s["key"] == key and s["version"] == version)
    return plain_values_from_seed(rs)


def duties(structure="unincorporated_association", registered=True, income=0, assets=None, fye=date(2026, 12, 31),
           version=2):
    key = {"cio": "accounts.england_wales.cio", "charitable_company": "accounts.england_wales.charitable_company"}.get(
        structure, "accounts.england_wales.unincorporated")
    res = annual_duties(structure=structure, registered=registered, gross_income=Decimal(income),
                        gross_assets=Decimal(assets) if assets is not None else None, year_end=fye,
                        rules=rules(key, version), rule_set_key=key, rule_set_version=version)
    return {d.key: d for d in res.duties}, res


def test_deadline_ten_months():
    assert filing_deadline(date(2026, 12, 31), 10) == date(2027, 10, 31)
    assert filing_deadline(date(2027, 3, 31), 10) == date(2028, 1, 31)
    assert filing_deadline(date(2027, 4, 30), 10) == date(2028, 2, 29)  # leap year clamp


def test_reminders():
    rd = reminder_dates(date(2027, 10, 31), [90, 60, 30, 14, 0, -7])
    assert rd[0] == (90, date(2027, 8, 2))
    assert rd[-1] == (-7, date(2027, 11, 7))


@pytest.mark.parametrize("income,expected", [(9000, "annual_update"), (10000, "annual_update"), (10001, "annual_return")])
def test_annual_return_threshold(income, expected):
    d, _ = duties(income=income)
    assert expected in d


def test_tar_submission_threshold():
    d, _ = duties(income=25000)
    assert not d["submit_accounts_tar"].required
    d, _ = duties(income=25001)
    assert d["submit_accounts_tar"].required


def test_new_ie_threshold_40k():
    d, _ = duties(income=35000)
    assert "no_external_scrutiny" in d
    d, _ = duties(income=40001)
    assert "independent_examination" in d


def test_old_ie_threshold_25k_for_earlier_years():
    d, _ = duties(income=35000, fye=date(2026, 3, 31), version=1)
    assert "independent_examination" in d


def test_receipts_and_payments_up_to_500k():
    d, _ = duties(income=500000)
    assert "receipts_payments_permitted" in d
    d, _ = duties(income=500001)
    assert "accruals_accounts" in d
    assert "qualified examiner" in d["independent_examination"].label


def test_audit_thresholds():
    d, _ = duties(income=1500001)
    assert "audit" in d
    d, _ = duties(income=600000, assets=5000001)
    assert "audit" in d
    d, _ = duties(income=600000, assets=4000000)
    assert "audit" not in d


def test_cio_always_files():
    d, _ = duties(structure="cio", income=2000)
    assert d["annual_return"].required and d["submit_accounts_tar"].required


def test_company_always_accruals_and_companies_house_note():
    d, res = duties(structure="charitable_company", income=20000)
    assert "accruals_accounts" in d
    assert any("Companies House" in n for n in res.notes)


def test_excepted_church_no_annual_return_but_scrutiny_still_applies():
    d, _ = duties(registered=False, income=60000)
    assert not d["annual_return"].required
    assert "independent_examination" in d


def test_deadline_on_required_duties():
    d, _ = duties(income=30000, fye=date(2026, 12, 31))
    assert d["annual_return"].deadline == date(2027, 10, 31)
