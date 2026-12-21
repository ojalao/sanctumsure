"""Phase 5: annual compliance years and approvals, governance policies and reviews, safeguarding
oversight, serious incident log, risk register, insurance, reminder settings and reminder log.

Revision ID: 0006
Revises: 0005
"""
import os

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

TABLES = ["compliance_years", "compliance_approvals", "governance_policies", "policy_reviews", "safeguarding_oversight",
          "serious_incidents", "risk_register", "insurance_records", "compliance_settings", "reminder_log"]
UPDATABLE = ["compliance_years", "governance_policies", "safeguarding_oversight", "serious_incidents", "risk_register",
             "insurance_records", "compliance_settings"]


def _org(pk=False):
    return sa.Column("organisation_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organisations.id", ondelete="CASCADE"),
                     nullable=False, primary_key=pk)


def _ts():
    t = sa.DateTime(timezone=True)
    return [sa.Column("created_at", t, server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", t, server_default=sa.func.now(), nullable=False)]


def _fk(name, table, nullable=True):
    return sa.Column(name, postgresql.UUID(as_uuid=True), sa.ForeignKey(f"{table}.id", ondelete="SET NULL"), nullable=nullable)


def upgrade() -> None:
    uuid = postgresql.UUID(as_uuid=True)
    jsonb = postgresql.JSONB(astext_type=sa.Text())
    ts = sa.DateTime(timezone=True)
    op.create_table(
        "compliance_years",
        sa.Column("id", uuid, primary_key=True), _org(),
        sa.Column("year_end", sa.Date, nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("steps", jsonb, nullable=False),
        sa.Column("duties", jsonb),
        sa.Column("registered_at_open", sa.Boolean, nullable=False),
        sa.Column("deadline", sa.Date),
        _fk("accounts_document_id", "document_records"), _fk("examiner_report_document_id", "document_records"),
        _fk("tar_document_id", "document_records"),
        sa.Column("tar_sections", jsonb), sa.Column("tar_status", sa.String(20)),
        sa.Column("return_answers", jsonb, nullable=False),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("pack_hash", sa.String(64)),
        sa.Column("approval_rule", sa.String(20), nullable=False),
        sa.Column("submitted_on", sa.Date), sa.Column("submission_reference", sa.String(120)), _fk("submitted_by", "users"),
        sa.Column("archived_at", ts), _fk("archived_by", "users"), _fk("opened_by", "users"),
        *_ts(),
        sa.UniqueConstraint("organisation_id", "year_end", name="uq_compliance_years_org_year_end"),
    )
    op.create_table(
        "compliance_approvals",
        sa.Column("id", uuid, primary_key=True), _org(),
        sa.Column("compliance_year_id", uuid, sa.ForeignKey("compliance_years.id", ondelete="CASCADE"), nullable=False),
        sa.Column("trustee_id", uuid, sa.ForeignKey("trustees.id", ondelete="CASCADE"), nullable=False),
        _fk("user_id", "users"),
        sa.Column("revision", sa.Integer, nullable=False), sa.Column("pack_hash", sa.String(64), nullable=False),
        sa.Column("decision", sa.String(30), nullable=False), sa.Column("comment", sa.Text),
        sa.Column("signed_name", sa.String(200), nullable=False), sa.Column("ip", sa.String(64)),
        sa.Column("created_at", ts, server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_compliance_approvals_compliance_year_id", "compliance_approvals", ["compliance_year_id"])
    op.create_table(
        "governance_policies",
        sa.Column("id", uuid, primary_key=True), _org(),
        sa.Column("policy_type", sa.String(40), nullable=False), sa.Column("title", sa.String(200), nullable=False),
        _fk("document_id", "document_records"),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("adopted_on", sa.Date), sa.Column("last_reviewed_on", sa.Date), sa.Column("review_due", sa.Date),
        sa.Column("from_template", sa.String(60)), sa.Column("owner_name", sa.String(200)), _fk("created_by", "users"),
        *_ts(),
    )
    op.create_table(
        "policy_reviews",
        sa.Column("id", uuid, primary_key=True), _org(),
        sa.Column("policy_id", uuid, sa.ForeignKey("governance_policies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("reviewed_on", sa.Date, nullable=False), sa.Column("outcome", sa.String(20), nullable=False),
        sa.Column("notes", sa.Text), sa.Column("approved_at_meeting_on", sa.Date), sa.Column("next_review_due", sa.Date),
        _fk("reviewed_by", "users"),
        sa.Column("created_at", ts, server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_policy_reviews_policy_id", "policy_reviews", ["policy_id"])
    op.create_table(
        "safeguarding_oversight",
        _org(pk=True),
        sa.Column("lead_name", sa.String(200)), _fk("lead_user_id", "users"), sa.Column("deputy_name", sa.String(200)),
        _fk("trustee_lead_id", "trustees"), _fk("policy_id", "governance_policies"),
        sa.Column("last_training_on", sa.Date), sa.Column("last_trustee_review_on", sa.Date),
        sa.Column("actions", jsonb, nullable=False), _fk("updated_by", "users"),
        *_ts(),
    )
    op.create_table(
        "serious_incidents",
        sa.Column("id", uuid, primary_key=True), _org(),
        sa.Column("became_aware_on", sa.Date, nullable=False), sa.Column("category", sa.String(40), nullable=False),
        sa.Column("summary", sa.String(600), nullable=False), sa.Column("status", sa.String(30), nullable=False),
        sa.Column("reported_on", sa.Date), sa.Column("commission_reference", sa.String(120)),
        sa.Column("other_bodies_notified", sa.String(300)), sa.Column("decision_reason", sa.Text),
        _fk("decided_by", "users"), sa.Column("decided_at", ts), _fk("created_by", "users"),
        *_ts(),
    )
    op.create_table(
        "risk_register",
        sa.Column("id", uuid, primary_key=True), _org(),
        sa.Column("title", sa.String(200), nullable=False), sa.Column("category", sa.String(40), nullable=False),
        sa.Column("likelihood", sa.Integer, nullable=False), sa.Column("impact", sa.Integer, nullable=False),
        sa.Column("controls", sa.Text), sa.Column("owner_name", sa.String(200)), sa.Column("review_due", sa.Date),
        sa.Column("status", sa.String(20), nullable=False),
        *_ts(),
        sa.CheckConstraint("likelihood BETWEEN 1 AND 5 AND impact BETWEEN 1 AND 5", name="ck_risk_scores"),
    )
    op.create_table(
        "insurance_records",
        sa.Column("id", uuid, primary_key=True), _org(),
        sa.Column("cover_type", sa.String(60), nullable=False), sa.Column("insurer", sa.String(200)),
        sa.Column("starts_on", sa.Date), sa.Column("expires_on", sa.Date, nullable=False),
        _fk("document_id", "document_records"), sa.Column("notes", sa.Text),
        *_ts(),
    )
    op.create_table(
        "compliance_settings",
        _org(pk=True),
        sa.Column("recipient_user_ids", jsonb, nullable=False),
        sa.Column("email_reminders", sa.Boolean, nullable=False),
        sa.Column("policy_review_months", sa.Integer),
        *_ts(),
    )
    op.create_table(
        "reminder_log",
        sa.Column("id", uuid, primary_key=True), _org(),
        sa.Column("subject_type", sa.String(40), nullable=False), sa.Column("subject_id", sa.Uuid, nullable=False),
        sa.Column("due_on", sa.Date, nullable=False), sa.Column("offset_days", sa.Integer, nullable=False),
        sa.Column("recipients", sa.Integer, nullable=False),
        sa.Column("sent_at", ts, server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("subject_type", "subject_id", "due_on", "offset_days", name="uq_reminder_once"),
    )
    for t in ["compliance_years", "governance_policies", "policy_reviews", "serious_incidents", "risk_register",
              "insurance_records", "reminder_log", "compliance_approvals"]:
        op.create_index(f"ix_{t}_organisation_id", t, ["organisation_id"])

    app_role = os.environ.get("APP_DB_ROLE", "sanctumsure_app")
    for t in TABLES:
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY {t}_tenant ON {t} FOR ALL USING (app_can_access_org(organisation_id))
                       WITH CHECK (app_can_access_org(organisation_id))""")
        op.execute(f"GRANT SELECT, INSERT ON {t} TO {app_role}")
    op.execute(f"GRANT UPDATE ON {', '.join(UPDATABLE)} TO {app_role}")


def downgrade() -> None:
    for t in reversed(TABLES):
        op.execute(f"DROP POLICY IF EXISTS {t}_tenant ON {t}")
        op.drop_table(t)
