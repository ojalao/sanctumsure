"""Phase 7: plans, subscriptions, invoices, Stripe webhook log, support tickets and messages.

Revision ID: 0008
Revises: 0007
"""
import os

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

SUPPORT = "app_has_platform_role(ARRAY['platform_support_admin','platform_super_admin'])"


def _fk(name, table, nullable=True, ondelete="SET NULL"):
    return sa.Column(name, postgresql.UUID(as_uuid=True), sa.ForeignKey(f"{table}.id", ondelete=ondelete), nullable=nullable)


def upgrade() -> None:
    uuid = postgresql.UUID(as_uuid=True)
    jsonb = postgresql.JSONB(astext_type=sa.Text())
    ts = sa.DateTime(timezone=True)
    stamps = [sa.Column("created_at", ts, server_default=sa.func.now(), nullable=False),
              sa.Column("updated_at", ts, server_default=sa.func.now(), nullable=False)]
    op.create_table(
        "plans",
        sa.Column("id", uuid, primary_key=True),
        sa.Column("code", sa.String(40), nullable=False, unique=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("tier", sa.String(20), nullable=False),
        sa.Column("description", sa.Text, nullable=False),
        sa.Column("features", jsonb, nullable=False),
        sa.Column("limits", jsonb, nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("price_month_pence", sa.Integer, nullable=False),
        sa.Column("price_year_pence", sa.Integer, nullable=False),
        sa.Column("stripe_price_month", sa.String(100)), sa.Column("stripe_price_year", sa.String(100)),
        sa.Column("trial_days", sa.Integer, nullable=False),
        sa.Column("active", sa.Boolean, nullable=False),
        sa.Column("sort_order", sa.Integer, nullable=False),
        *stamps,
    )
    op.create_table(
        "subscriptions",
        sa.Column("id", uuid, primary_key=True),
        _fk("organisation_id", "organisations", nullable=False, ondelete="CASCADE"),
        sa.Column("plan_id", uuid, sa.ForeignKey("plans.id"), nullable=False),
        sa.Column("interval", sa.String(10), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("billing_method", sa.String(10), nullable=False),
        sa.Column("trial_ends_at", ts), sa.Column("current_period_end", ts),
        sa.Column("cancel_at_period_end", sa.Boolean, nullable=False),
        sa.Column("cancelled_at", ts),
        sa.Column("stripe_customer_id", sa.String(100)),
        sa.Column("stripe_subscription_id", sa.String(100), unique=True),
        sa.Column("notes", sa.Text),
        *stamps,
        sa.UniqueConstraint("organisation_id", name="uq_subscription_org"),
    )
    op.create_index("ix_subscriptions_stripe_customer_id", "subscriptions", ["stripe_customer_id"])
    op.create_table(
        "billing_invoices",
        sa.Column("id", uuid, primary_key=True),
        _fk("organisation_id", "organisations", nullable=False, ondelete="CASCADE"),
        _fk("subscription_id", "subscriptions"),
        sa.Column("source", sa.String(10), nullable=False),
        sa.Column("number", sa.String(60)), sa.Column("description", sa.Text),
        sa.Column("amount_pence", sa.Integer, nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("period_start", sa.Date), sa.Column("period_end", sa.Date),
        sa.Column("issued_at", ts, nullable=False), sa.Column("paid_at", ts),
        sa.Column("hosted_url", sa.String(500)), sa.Column("pdf_url", sa.String(500)),
        sa.Column("stripe_invoice_id", sa.String(100), unique=True),
        sa.Column("created_at", ts, server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_billing_invoices_organisation_id", "billing_invoices", ["organisation_id"])
    op.create_table(
        "stripe_events",
        sa.Column("id", sa.String(100), primary_key=True),
        sa.Column("type", sa.String(100), nullable=False),
        sa.Column("outcome", sa.String(40), nullable=False),
        sa.Column("received_at", ts, server_default=sa.func.now(), nullable=False),
    )
    op.execute("CREATE SEQUENCE support_ticket_ref_seq START 1001")
    op.create_table(
        "support_tickets",
        sa.Column("id", uuid, primary_key=True),
        _fk("organisation_id", "organisations", nullable=False, ondelete="CASCADE"),
        sa.Column("reference", sa.Integer, nullable=False, unique=True,
                  server_default=sa.text("nextval('support_ticket_ref_seq')")),
        _fk("created_by", "users"),
        sa.Column("subject", sa.String(200), nullable=False),
        sa.Column("category", sa.String(30), nullable=False),
        sa.Column("priority", sa.String(10), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        _fk("assigned_to", "users"),
        sa.Column("last_activity_at", ts, nullable=False),
        sa.Column("resolved_at", ts),
        *stamps,
    )
    op.create_index("ix_support_tickets_organisation_id", "support_tickets", ["organisation_id"])
    op.create_table(
        "support_messages",
        sa.Column("id", uuid, primary_key=True),
        _fk("ticket_id", "support_tickets", nullable=False, ondelete="CASCADE"),
        _fk("organisation_id", "organisations", nullable=False, ondelete="CASCADE"),
        _fk("author_id", "users"),
        sa.Column("from_support", sa.Boolean, nullable=False),
        sa.Column("internal", sa.Boolean, nullable=False),
        sa.Column("body", sa.Text, nullable=False),
        sa.Column("created_at", ts, server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_support_messages_ticket_id", "support_messages", ["ticket_id"])

    app_role = os.environ.get("APP_DB_ROLE", "sanctumsure_app")
    super_admin = "app_is_system() OR app_has_platform_role(ARRAY['platform_super_admin'])"
    op.execute("ALTER TABLE plans ENABLE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY plans_read ON plans FOR SELECT USING (app_is_system() OR app_current_user() IS NOT NULL)")
    op.execute(f"CREATE POLICY plans_insert ON plans FOR INSERT WITH CHECK ({super_admin})")
    op.execute(f"CREATE POLICY plans_update ON plans FOR UPDATE USING ({super_admin}) WITH CHECK ({super_admin})")
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON plans TO {app_role}")
    # Billing records belong to the customer: visible to those with access to the account organisation.
    # Changes come from webhooks and checks run as trusted system jobs, or from platform super admins.
    for t in ["subscriptions", "billing_invoices"]:
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY {t}_read ON {t} FOR SELECT USING (app_can_access_org(organisation_id))")
        op.execute(f"CREATE POLICY {t}_insert ON {t} FOR INSERT WITH CHECK ({super_admin})")
        op.execute(f"CREATE POLICY {t}_update ON {t} FOR UPDATE USING ({super_admin}) WITH CHECK ({super_admin})")
        op.execute(f"GRANT SELECT, INSERT, UPDATE ON {t} TO {app_role}")
    op.execute("ALTER TABLE stripe_events ENABLE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY stripe_events_system ON stripe_events FOR ALL USING (app_is_system()) WITH CHECK (app_is_system())")
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON stripe_events TO {app_role}")
    op.execute("ALTER TABLE support_tickets ENABLE ROW LEVEL SECURITY")
    op.execute(f"""CREATE POLICY support_tickets_access ON support_tickets FOR ALL
                   USING (app_can_access_org(organisation_id) OR {SUPPORT})
                   WITH CHECK (app_can_access_org(organisation_id) OR {SUPPORT})""")
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON support_tickets TO {app_role}")
    op.execute("ALTER TABLE support_messages ENABLE ROW LEVEL SECURITY")
    op.execute(f"""CREATE POLICY support_messages_read ON support_messages FOR SELECT
                   USING ({SUPPORT} OR app_is_system() OR (NOT internal AND app_can_access_org(organisation_id)))""")
    op.execute(f"""CREATE POLICY support_messages_insert ON support_messages FOR INSERT
                   WITH CHECK ({SUPPORT} OR app_is_system()
                               OR (NOT internal AND NOT from_support AND app_can_access_org(organisation_id)))""")
    op.execute(f"GRANT SELECT, INSERT ON support_messages TO {app_role}")
    op.execute(f"GRANT USAGE ON SEQUENCE support_ticket_ref_seq TO {app_role}")


def downgrade() -> None:
    for t in ["support_messages", "support_tickets", "stripe_events", "billing_invoices", "subscriptions", "plans"]:
        op.drop_table(t)
    op.execute("DROP SEQUENCE IF EXISTS support_ticket_ref_seq")
