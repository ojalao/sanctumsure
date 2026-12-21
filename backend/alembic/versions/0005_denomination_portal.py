"""Phase 4: import batches, support assignments, organisation messages; charity-number lookup.

Revision ID: 0005
Revises: 0004
"""
import os

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

TABLES = ["import_batches", "support_assignments", "org_messages"]


def upgrade() -> None:
    uuid = postgresql.UUID(as_uuid=True)
    jsonb = postgresql.JSONB(astext_type=sa.Text())
    ts = sa.DateTime(timezone=True)
    op.create_table(
        "import_batches",
        sa.Column("id", uuid, primary_key=True),
        sa.Column("organisation_id", uuid, sa.ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("headers", jsonb, nullable=False),
        sa.Column("rows", jsonb),
        sa.Column("row_count", sa.Integer, nullable=False),
        sa.Column("suggested_mapping", jsonb, nullable=False),
        sa.Column("mapping", jsonb, nullable=False),
        sa.Column("options", jsonb, nullable=False),
        sa.Column("validation", jsonb),
        sa.Column("result", jsonb),
        sa.Column("created_by", uuid, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("committed_by", uuid, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("committed_at", ts),
        sa.Column("created_at", ts, server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", ts, server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_import_batches_organisation_id", "import_batches", ["organisation_id"])
    op.create_table(
        "support_assignments",
        sa.Column("id", uuid, primary_key=True),
        sa.Column("organisation_id", uuid, sa.ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", uuid, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("note", sa.Text),
        sa.Column("assigned_by", uuid, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", ts, server_default=sa.func.now(), nullable=False),
        sa.Column("ended_at", ts),
    )
    op.create_index("ix_support_assignments_organisation_id", "support_assignments", ["organisation_id"])
    op.create_table(
        "org_messages",
        sa.Column("id", uuid, primary_key=True),
        sa.Column("organisation_id", uuid, sa.ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("audience", jsonb, nullable=False),
        sa.Column("subject", sa.String(200), nullable=False),
        sa.Column("body", sa.Text, nullable=False),
        sa.Column("church_count", sa.Integer, nullable=False),
        sa.Column("recipient_count", sa.Integer, nullable=False),
        sa.Column("sent_by", uuid, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", ts, server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_org_messages_organisation_id", "org_messages", ["organisation_id"])

    app_role = os.environ.get("APP_DB_ROLE", "sanctumsure_app")
    for t in TABLES:
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY {t}_tenant ON {t} FOR ALL USING (app_can_access_org(organisation_id))
                       WITH CHECK (app_can_access_org(organisation_id))""")
        op.execute(f"GRANT SELECT, INSERT ON {t} TO {app_role}")
    op.execute(f"GRANT UPDATE ON import_batches, support_assignments TO {app_role}")

    # Duplicate detection across tenants without revealing the other church: answers only
    # "does any church on the platform already hold this charity number?" (the Register of
    # Charities is public, so a yes/no leaks nothing that is not already public).
    op.execute("""
    CREATE OR REPLACE FUNCTION app_charity_number_in_use(num text) RETURNS boolean
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
      SELECT EXISTS (SELECT 1 FROM church_profiles WHERE charity_number = num)
    $$;
    """)
    op.execute(f"REVOKE ALL ON FUNCTION app_charity_number_in_use(text) FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION app_charity_number_in_use(text) TO {app_role}")


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS app_charity_number_in_use(text)")
    for t in reversed(TABLES):
        op.execute(f"DROP POLICY IF EXISTS {t}_tenant ON {t}")
        op.drop_table(t)
