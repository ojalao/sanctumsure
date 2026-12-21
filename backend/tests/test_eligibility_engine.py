"""Scenario tests for the eligibility engine (spec section 26).

Outcomes must follow the legal conditions, not income alone.
"""
from datetime import date

import pytest

from app.engines.eligibility import Outcome, assess
from app.engines.ruleview import rule_values_from_seed
from app.seed.rules import REGISTRATION_V1

RULES = rule_values_from_seed(REGISTRATION_V1)
TODAY = date(2026, 12, 21)

BASE = {
    "country": "england", "already_registered": False, "charitable_purposes_exclusive": "yes",
    "part_of_larger_charity": "no", "legal_structure": "unincorporated_association",
    "wholly_or_mainly_religion": True, "denomination_body_key": None, "affiliation_condition": None,
    "gross_income": 20000, "income_basis": "last_financial_year", "governing_document_status": "complete",
}


def run(**over):
    return assess({**BASE, **over}, RULES, TODAY)


def test_1_small_independent_church_under_5k():
    res = run(denomination_body_key="independent", gross_income=3200)
    assert res.outcome == Outcome.voluntary
    assert any("exceptional circumstances" in r.text for r in res.reasons)


def test_2_affiliated_qualifying_denomination_excepted():
    res = run(denomination_body_key="baptist_union_gb", affiliation_condition="public_worship", gross_income=64000)
    assert res.outcome == Outcome.excepted_prepare
    assert "31 March 2031" in " ".join(r.text for r in res.reasons)
    assert "will need to be registered" in res.after_exception_ends
    assert {c.rule_key for c in res.citations} >= {"excepted_church_bodies", "church_exception_end_date"}


def test_3_part_of_larger_registered_charity():
    res = run(part_of_larger_charity="yes")
    assert res.outcome == Outcome.part_of_another


def test_4_income_below_5000_listed_body_still_excepted_and_post_2031_projection():
    res = run(denomination_body_key="methodist_church", affiliation_condition="public_worship", gross_income=4000)
    assert res.outcome == Outcome.excepted_prepare
    assert "would not be required to register" in res.after_exception_ends


@pytest.mark.parametrize("income", [5001, 50000, 100000])
def test_5_income_between_5k_and_100k_non_listed_must_register(income):
    # e.g. a Pentecostal church not connected with a listed body
    res = run(denomination_body_key="other", gross_income=income)
    assert res.outcome == Outcome.registration_required
    assert any("not one of the bodies listed" in r.text for r in res.reasons)


def test_5b_income_exactly_5000_not_required():
    assert run(denomination_body_key="other", gross_income=5000).outcome == Outcome.voluntary


def test_6_listed_body_over_100k_must_register():
    res = run(denomination_body_key="church_of_england", affiliation_condition="public_worship", gross_income=150000)
    assert res.outcome == Outcome.registration_required
    assert any("limit for excepted charities" in r.text for r in res.reasons)


def test_6b_exactly_100k_still_excepted():
    res = run(denomination_body_key="church_of_england", affiliation_condition="public_worship", gross_income=100000)
    assert res.outcome == Outcome.excepted_prepare


def test_7_cio_must_register_regardless_of_income_or_denomination():
    res = run(legal_structure="cio", denomination_body_key="baptist_union_gb", affiliation_condition="public_worship",
              gross_income=1000)
    assert res.outcome == Outcome.registration_required


def test_8_incomplete_governing_documents_flagged_not_outcome_changing():
    res = run(denomination_body_key="other", gross_income=30000, governing_document_status="incomplete")
    assert res.outcome == Outcome.registration_required
    assert any("governing document" in f for f in res.flags)


def test_9_trustees_overseas_flag():
    res = run(denomination_body_key="other", gross_income=30000, trustees_overseas=2)
    assert any("outside the UK" in f for f in res.flags)
    assert res.outcome == Outcome.registration_required


def test_10_multiple_property_arrangements_flag():
    res = run(denomination_body_key="other", gross_income=30000,
              property_arrangements=["church_trustees", "denominational_property_trust"])
    assert any("property-holding" in f for f in res.flags)


def test_christian_church_not_automatically_excepted_formerly_excepted_body():
    res = run(denomination_body_key="church_of_the_nazarene", affiliation_condition="public_worship", gross_income=40000)
    assert res.outcome == Outcome.registration_required
    assert any("no longer excepted" in r.text for r in res.reasons)


def test_listed_body_but_condition_unknown_needs_further_assessment():
    res = run(denomination_body_key="urc", affiliation_condition="unsure", gross_income=40000)
    assert res.outcome == Outcome.further_assessment


def test_methodist_accounts_condition_only_applies_to_methodist():
    ok = run(denomination_body_key="methodist_church", affiliation_condition="accounts_to_methodist_body")
    assert ok.outcome == Outcome.excepted_prepare
    not_ok = run(denomination_body_key="fiec", affiliation_condition="accounts_to_methodist_body",
                 wholly_or_mainly_religion=True)
    assert not_ok.outcome == Outcome.registration_required


def test_not_wholly_religion_not_excepted():
    res = run(denomination_body_key="fiec", affiliation_condition="public_worship", wholly_or_mainly_religion=False)
    assert res.outcome == Outcome.registration_required


def test_after_exception_end_date_general_rule_applies():
    res = assess({**BASE, "denomination_body_key": "baptist_union_gb", "affiliation_condition": "public_worship",
                  "gross_income": 64000}, RULES, date(2031, 4, 1))
    assert res.outcome == Outcome.registration_required
    assert any("ended on 31 March 2031" in r.text for r in res.reasons)


def test_scotland_outside_jurisdiction():
    assert run(country="scotland").outcome == Outcome.outside_jurisdiction


def test_already_registered_needs_number():
    assert run(already_registered=True, charity_number="1234567").outcome == Outcome.already_registered
    assert run(already_registered=True).outcome == Outcome.further_assessment


def test_charitable_company_in_listed_body_requires_professional_review():
    res = run(legal_structure="charitable_company", denomination_body_key="baptist_union_gb",
              affiliation_condition="public_worship")
    assert res.outcome == Outcome.further_assessment


def test_missing_income_and_structure():
    assert run(gross_income=None).outcome == Outcome.further_assessment
    assert run(legal_structure="unknown").outcome == Outcome.further_assessment


def test_thresholds_come_from_rules_not_code():
    import copy
    rs = copy.deepcopy(REGISTRATION_V1)
    for x in rs["rules"]:
        if x["key"] == "general_registration_income_threshold":
            x["value"] = 10000
    res = assess({**BASE, "denomination_body_key": "other", "gross_income": 8000}, rule_values_from_seed(rs), TODAY)
    assert res.outcome == Outcome.voluntary


def test_every_outcome_has_reason_and_disclaimer():
    for over in [{}, {"country": "scotland"}, {"legal_structure": "cio"}, {"part_of_larger_charity": "yes"}]:
        res = run(**over)
        assert res.reasons and res.disclaimer
