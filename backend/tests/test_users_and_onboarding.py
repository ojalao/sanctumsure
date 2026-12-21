from tests.conftest import PASSWORD, login, make_platform_user, signup, unique_email


def _invite(admin, org_id, role, email=None):
    email = email or unique_email(role)
    r = admin.post(f"/api/orgs/{org_id}/invitations", json={"email": email, "role": role})
    assert r.status_code == 201, r.text
    return email, r.json()["dev_token"]


def test_invite_roles_and_permissions(client):
    admin = signup(client, "Perm Church")
    cid = admin.first_org()
    email, tok = _invite(admin, cid, "church_trustee")
    assert client.post("/api/auth/invitations/accept", json={"token": tok, "full_name": "Tess Trustee",
                                                             "password": PASSWORD}).status_code == 200
    # Token is single use
    assert client.post("/api/auth/invitations/accept", json={"token": tok, "full_name": "x", "password": PASSWORD}).status_code == 400
    trustee = login(client, email)
    assert trustee.get(f"/api/churches/{cid}/dashboard").status_code == 200
    assert trustee.patch(f"/api/churches/{cid}/onboarding", json={"town": "X"}).status_code == 403
    assert trustee.post(f"/api/orgs/{cid}/invitations", json={"email": unique_email(), "role": "church_admin"}).status_code == 403
    perms = trustee.get(f"/api/orgs/{cid}/my-permissions").json()
    assert perms["roles"] == ["church_trustee"] and "application.approve" in perms["permissions"]
    # Church admin cannot grant platform roles (no privilege escalation)
    assert admin.post(f"/api/orgs/{cid}/invitations", json={"email": unique_email(), "role": "platform_super_admin"}).status_code == 403
    # Members listing and suspension
    members = admin.get(f"/api/orgs/{cid}/members").json()
    tm = next(m for m in members if m["email"] == email)
    assert admin.patch(f"/api/orgs/{cid}/members/{tm['membership_id']}", json={"status": "suspended"}).json()["status"] == "suspended"
    assert trustee.get(f"/api/churches/{cid}/dashboard").status_code == 404
    own = next(m for m in members if m["email"] == admin.email)
    assert admin.patch(f"/api/orgs/{cid}/members/{own['membership_id']}", json={"status": "revoked"}).status_code == 422


def test_user_can_hold_roles_in_two_churches(client):
    a = signup(client, "Church One")
    b = signup(client, "Church Two")
    email, tok = _invite(b.client and b, b.first_org(), "treasurer", email=a.email)
    r = client.post("/api/auth/invitations/accept", json={"token": tok, "password": PASSWORD})
    assert r.status_code == 200
    roles = {(m["organisation_name"], m["role"]) for m in a.me()["memberships"]}
    assert roles == {("Church One", "church_admin"), ("Church Two", "treasurer")}


def test_existing_user_must_prove_password_to_accept(client):
    a = signup(client, "Proof One")
    b = signup(client, "Proof Two")
    _, tok = _invite(b, b.first_org(), "read_only", email=a.email)
    assert client.post("/api/auth/invitations/accept", json={"token": tok, "password": "wrong-password-1"}).status_code == 401


def test_trustee_private_fields_hidden_from_treasurer(client):
    admin = signup(client, "Privacy Church")
    cid = admin.first_org()
    admin.post(f"/api/churches/{cid}/trustees", json={"full_name": "Pat Private", "date_of_birth": "1960-05-05",
                                                      "home_address": "1 Secret Lane"})
    email, tok = _invite(admin, cid, "treasurer")
    client.post("/api/auth/invitations/accept", json={"token": tok, "full_name": "Tom Treasurer", "password": PASSWORD})
    t = login(client, email)
    row = t.get(f"/api/churches/{cid}/trustees").json()[0]
    assert "date_of_birth" not in row and "home_address" not in row
    assert admin.get(f"/api/churches/{cid}/trustees").json()[0]["home_address"] == "1 Secret Lane"


def test_onboarding_save_resume_complete(client):
    a = signup(client, "Wizard Church")
    cid = a.first_org()
    st = a.get(f"/api/churches/{cid}/onboarding").json()
    assert st["current_step"] == 1 and len(st["steps"]) == 12
    r = a.patch(f"/api/churches/{cid}/onboarding", json={"step": 2, "address_line1": "2 High St", "town": "Leeds",
                                                         "postcode": "LS1 1AA", "country": "england"})
    assert r.json()["current_step"] == 2
    assert a.post(f"/api/churches/{cid}/onboarding/complete").status_code == 422
    # Resume later: progress is persisted
    assert a.get(f"/api/churches/{cid}/onboarding").json()["profile"]["town"] == "Leeds"
    a.patch(f"/api/churches/{cid}/onboarding", json={
        "step": 8, "is_independent": True, "email": "office@wizard.example.org", "legal_structure": "unincorporated_association",
        "separate_charity": "yes", "estimated_annual_income": 22000, "financial_year_end_month": 3,
        "financial_year_end_day": 31, "number_of_trustees": 4})
    r = a.post(f"/api/churches/{cid}/onboarding/complete")
    assert r.status_code == 200, r.text
    dash = a.get(f"/api/churches/{cid}/dashboard").json()
    assert dash["items"][0]["light"] == "green"
    actions = [x["action"] for x in a.get(f"/api/orgs/{cid}/audit").json()]
    assert "church.onboarding_completed" in actions and "church.profile_updated" in actions


def test_onboarding_validation(client):
    a = signup(client, "Validation Church")
    cid = a.first_org()
    assert a.patch(f"/api/churches/{cid}/onboarding", json={"estimated_annual_income": -5}).status_code == 422
    assert a.patch(f"/api/churches/{cid}/onboarding", json={"charity_number": "abc"}).status_code == 422
    assert a.patch(f"/api/churches/{cid}/onboarding", json={"country": "mars"}).status_code == 422


def test_platform_super_admin_sees_all_support_admin_does_not(client):
    church = signup(client, "Platform visible church")
    super_email, support_email = unique_email("super"), unique_email("support")
    make_platform_user(super_email, "platform_super_admin", cascades=True)
    make_platform_user(support_email, "platform_support_admin")
    sup = login(client, super_email)
    assert sup.get(f"/api/churches/{church.first_org()}/dashboard").status_code == 200
    supp = login(client, support_email)
    assert supp.get(f"/api/churches/{church.first_org()}/dashboard").status_code == 404
