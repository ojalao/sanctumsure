from tests.conftest import PASSWORD, login, make_platform_user, signup, unique_email

BAPTIST = {"country": "england", "is_independent": False, "denomination_name": "Baptist Union of Great Britain",
           "denomination_body_key": "baptist_union_gb", "affiliation_condition": "public_worship",
           "legal_structure": "unincorporated_association", "wholly_or_mainly_religion": True,
           "separate_charity": "yes", "already_registered": False, "estimated_annual_income": 64000}


def test_assessment_uses_profile_and_records_rule_version(client):
    a = signup(client, "Assess Church")
    cid = a.first_org()
    a.patch(f"/api/churches/{cid}/onboarding", json=BAPTIST)
    r = a.post(f"/api/churches/{cid}/assessments", json={"charitable_purposes_exclusive": "yes"})
    assert r.status_code == 201
    d = r.json()
    assert d["outcome"] == "currently_excepted_prepare_for_2031"
    assert d["rule_set_versions"] == {"registration.england_wales": 1}
    assert all(c["url"].startswith("https://www.") for c in d["result"]["citations"])
    # Re-run supersedes; history is kept
    a.post(f"/api/churches/{cid}/assessments", json={"gross_income": 150000})
    hist = a.get(f"/api/churches/{cid}/assessments").json()
    assert [h["is_current"] for h in hist] == [True, False]
    assert hist[0]["outcome"] == "registration_required"


def test_override_requires_authorised_professional_and_reason(client):
    a = signup(client, "Override Church")
    cid = a.first_org()
    a.patch(f"/api/churches/{cid}/onboarding", json=BAPTIST)
    aid = a.post(f"/api/churches/{cid}/assessments", json={}).json()["id"]
    body = {"outcome": "registration_required", "reason": "Trust deed shows the church is not connected with the Union."}
    assert a.post(f"/api/churches/{cid}/assessments/{aid}/override", json=body).status_code == 403
    inv = a.post(f"/api/orgs/{cid}/invitations", json={"email": "pro@test.example.org", "role": "external_adviser"}).json()
    client.post("/api/auth/invitations/accept", json={"token": inv["dev_token"], "full_name": "Pro Adviser", "password": PASSWORD})
    pro = login(client, "pro@test.example.org")
    assert pro.post(f"/api/churches/{cid}/assessments/{aid}/override", json={**body, "reason": "short"}).status_code == 422
    r = pro.post(f"/api/churches/{cid}/assessments/{aid}/override", json=body)
    assert r.status_code == 200
    out = r.json()
    assert out["outcome"] == "currently_excepted_prepare_for_2031"  # engine's own result is preserved
    assert out["effective_outcome"] == "registration_required"
    assert a.get(f"/api/churches/{cid}/dashboard").json()["eligibility"]["overridden"] is True


def test_rule_change_needs_second_regulatory_admin(client):
    e1, e2 = unique_email("reg1"), unique_email("reg2")
    make_platform_user(e1, "regulatory_admin")
    make_platform_user(e2, "regulatory_admin")
    r1, r2 = login(client, e1), login(client, e2)
    church = signup(client, "Rules church")
    assert church.post("/api/rules/proposals", json={}).status_code in (403, 422)
    proposal = {"key": "test.rules", "title": "Test", "effective_from": "2027-01-01",
                "change_summary": "Testing approval workflow.",
                "rules": [{"key": "x", "value": 1, "description": "d", "classification": "legal_requirement",
                           "citation_title": "t", "citation_url": "https://www.legislation.gov.uk/"}]}
    assert church.post("/api/rules/proposals", json=proposal).status_code == 403
    p = r1.post("/api/rules/proposals", json=proposal)
    assert p.status_code == 201 and p.json()["status"] == "pending_approval"
    assert r1.post(f"/api/rules/{p.json()['id']}/approve").status_code == 403
    assert r2.post(f"/api/rules/{p.json()['id']}/approve").json()["status"] == "active"


def test_compliance_duties_endpoint(client):
    a = signup(client, "Compliance Church")
    cid = a.first_org()
    a.patch(f"/api/churches/{cid}/onboarding", json={"legal_structure": "unincorporated_association",
                                                     "already_registered": True, "charity_number": "1234567"})
    a.put(f"/api/churches/{cid}/financial-years", json={"year_end": "2026-12-31", "gross_income": 45000})
    d = a.get(f"/api/churches/{cid}/compliance/duties", params={"year_end": "2026-12-31"}).json()
    keys = {x["key"]: x for x in d["duties"]}
    assert d["rule_set_version"] == 2
    assert keys["annual_return"]["deadline"] == "2027-10-31"
    assert [r["offset_days"] for r in keys["annual_return"]["reminders"]] == [90, 60, 30, 14, 0, -7]
    assert "independent_examination" in keys
    old = a.get(f"/api/churches/{cid}/compliance/duties", params={"year_end": "2025-12-31", "gross_income": 30000}).json()
    assert old["rule_set_version"] == 1
    assert "independent_examination" in {x["key"] for x in old["duties"]}
