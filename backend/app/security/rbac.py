"""Roles and permissions.

Roles are held per organisation (a user can be Treasurer at one church and
External Adviser at another). Hierarchical roles cascade to descendant
organisations; church-level roles do not. The database (RLS) decides which
organisations a user can *see*; this module decides what they can *do*.
"""
from enum import Enum


class Role(str, Enum):
    platform_super_admin = "platform_super_admin"
    platform_support_admin = "platform_support_admin"
    regulatory_admin = "regulatory_admin"
    denomination_admin = "denomination_admin"
    regional_admin = "regional_admin"
    church_admin = "church_admin"
    church_trustee = "church_trustee"
    church_secretary = "church_secretary"
    treasurer = "treasurer"
    compliance_officer = "compliance_officer"
    external_adviser = "external_adviser"
    read_only = "read_only"


ROLE_LABELS = {
    Role.platform_super_admin: "Platform Super Administrator",
    Role.platform_support_admin: "Platform Support Administrator",
    Role.regulatory_admin: "Regulatory Administrator",
    Role.denomination_admin: "Denomination Administrator",
    Role.regional_admin: "Regional Administrator",
    Role.church_admin: "Church Administrator",
    Role.church_trustee: "Church Trustee",
    Role.church_secretary: "Church Secretary",
    Role.treasurer: "Treasurer",
    Role.compliance_officer: "Compliance Officer",
    Role.external_adviser: "External Adviser",
    Role.read_only: "Read-only User",
}

CASCADING_ROLES = {Role.platform_super_admin, Role.denomination_admin, Role.regional_admin, Role.regulatory_admin}
PLATFORM_ROLES = {Role.platform_super_admin, Role.platform_support_admin, Role.regulatory_admin}


class P(str, Enum):
    org_view = "org.view"
    org_edit = "org.edit"
    org_create_child = "org.create_child"
    users_view = "users.view"
    users_manage = "users.manage"
    church_profile_edit = "church.profile.edit"
    assessment_run = "assessment.run"
    assessment_override = "assessment.override"
    trustees_view_private = "trustees.view_private"
    trustees_manage = "trustees.manage"
    finance_view = "finance.view"
    finance_edit = "finance.edit"
    compliance_manage = "compliance.manage"
    application_approve = "application.approve"
    audit_view = "audit.view"
    rules_view = "rules.view"
    rules_propose = "rules.propose"
    rules_approve = "rules.approve"
    platform_admin = "platform.admin"
    reports_view = "reports.view"
    docs_view = "documents.view"
    docs_view_confidential = "documents.view_confidential"
    docs_view_restricted = "documents.view_restricted"
    docs_upload = "documents.upload"
    docs_review = "documents.review"
    ai_settings = "documents.ai_settings"
    application_prepare = "application.prepare"
    application_submit = "application.record_submission"
    bulk_import = "churches.bulk_import"
    messages_send = "churches.message"
    billing_manage = "billing.manage"
    support_manage = "support.manage"


_ALL = set(P)
_CHURCH_RW = {P.org_view, P.org_edit, P.users_view, P.users_manage, P.church_profile_edit, P.assessment_run,
              P.trustees_view_private, P.trustees_manage, P.finance_view, P.finance_edit, P.compliance_manage,
              P.audit_view, P.rules_view, P.reports_view}
_DOCS_RW = {P.docs_view, P.docs_view_confidential, P.docs_upload, P.docs_review}
_APP = {P.application_prepare}

ROLE_PERMISSIONS: dict[Role, set[P]] = {
    Role.platform_super_admin: _ALL - {P.rules_approve},
    Role.platform_support_admin: {P.org_view, P.users_view, P.rules_view, P.audit_view, P.support_manage},
    Role.regulatory_admin: {P.rules_view, P.rules_propose, P.rules_approve, P.assessment_override},
    Role.denomination_admin: (_CHURCH_RW | _DOCS_RW | _APP | {P.org_create_child, P.assessment_override, P.bulk_import,
                                                           P.messages_send, P.billing_manage}) - {P.trustees_view_private},
    Role.regional_admin: {P.org_view, P.org_edit, P.org_create_child, P.users_view, P.users_manage, P.assessment_run,
                          P.finance_view, P.compliance_manage, P.rules_view, P.reports_view, P.docs_view, P.docs_view_confidential,
                          P.bulk_import, P.messages_send},
    Role.church_admin: _CHURCH_RW | _DOCS_RW | _APP | {P.docs_view_restricted, P.ai_settings, P.application_submit,
                                                        P.billing_manage},
    Role.church_trustee: {P.org_view, P.users_view, P.assessment_run, P.finance_view, P.application_approve,
                          P.rules_view, P.reports_view, P.docs_view, P.docs_view_confidential, P.docs_view_restricted},
    Role.church_secretary: {P.org_view, P.org_edit, P.users_view, P.church_profile_edit, P.trustees_manage,
                            P.trustees_view_private, P.rules_view, P.reports_view} | _DOCS_RW | _APP | {P.docs_view_restricted},
    Role.treasurer: {P.org_view, P.users_view, P.finance_view, P.finance_edit, P.rules_view, P.reports_view} | _DOCS_RW,
    Role.compliance_officer: {P.org_view, P.users_view, P.church_profile_edit, P.assessment_run, P.finance_view,
                              P.compliance_manage, P.audit_view, P.rules_view, P.reports_view} | _DOCS_RW | _APP | {P.application_submit},
    Role.external_adviser: {P.org_view, P.church_profile_edit, P.assessment_run, P.assessment_override, P.finance_view,
                            P.compliance_manage, P.rules_view, P.reports_view} | _DOCS_RW | _APP,
    Role.read_only: {P.org_view, P.rules_view, P.reports_view, P.docs_view},
}

# Roles a holder of users.manage may grant (prevents privilege escalation).
GRANTABLE_BY: dict[Role, set[Role]] = {
    Role.platform_super_admin: set(Role),
    Role.denomination_admin: {Role.regional_admin, Role.church_admin, Role.church_trustee, Role.church_secretary,
                              Role.treasurer, Role.compliance_officer, Role.read_only, Role.denomination_admin},
    Role.regional_admin: {Role.church_admin, Role.church_trustee, Role.church_secretary, Role.treasurer,
                          Role.compliance_officer, Role.read_only},
    Role.church_admin: {Role.church_admin, Role.church_trustee, Role.church_secretary, Role.treasurer,
                        Role.compliance_officer, Role.external_adviser, Role.read_only},
}


def permissions_for(roles: set[Role]) -> set[P]:
    out: set[P] = set()
    for r in roles:
        out |= ROLE_PERMISSIONS.get(r, set())
    return out


def is_admin_role(role: Role) -> bool:
    return role in {Role.platform_super_admin, Role.platform_support_admin, Role.regulatory_admin,
                    Role.denomination_admin, Role.regional_admin, Role.church_admin}
