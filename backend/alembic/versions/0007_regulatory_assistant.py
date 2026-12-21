"""Phase 6: regulatory sources, source versions, knowledge base, regulatory updates,
church review flags and the assistant usage log.

Revision ID: 0007
Revises: 0006
"""
import os

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

REFERENCE = ["regulatory_sources", "source_versions", "knowledge_chunks", "regulatory_updates"]
REG_ADMIN = "app_is_system() OR app_has_platform_role(ARRAY['regulatory_admin','platform_super_admin'])"


def _fk(name, table, nullable=True, ondelete="SET NULL"):
    return sa.Column(name, postgresql.UUID(as_uuid=True), sa.ForeignKey(f"{table}.id", ondelete=ondelete), nullable=nullable)


def upgrade() -> None:
    uuid = postgresql.UUID(as_uuid=True)
    jsonb = postgresql.JSONB(astext_type=sa.Text())
    ts = sa.DateTime(timezone=True)
    stamps = [sa.Column("created_at", ts, server_default=sa.func.now(), nullable=False),
              sa.Column("updated_at", ts, server_default=sa.func.now(), nullable=False)]
    op.create_table(
        "regulatory_sources",
        sa.Column("id", uuid, primary_key=True),
        sa.Column("key", sa.String(100), nullable=False, unique=True),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("publisher", sa.String(40), nullable=False),
        sa.Column("url", sa.String(500), nullable=False),
        sa.Column("monitor_method", sa.String(30), nullable=False),
        sa.Column("monitor_enabled", sa.Boolean, nullable=False),
        sa.Column("workflows", jsonb, nullable=False),
        sa.Column("rule_keys", jsonb, nullable=False),
        sa.Column("publisher_updated_at", ts), sa.Column("last_checked_at", ts),
        sa.Column("last_check_status", sa.String(30)), sa.Column("last_check_error", sa.Text),
        sa.Column("reviewed_at", ts), _fk("reviewed_by", "users"),
        *stamps,
    )
    op.create_table(
        "source_versions",
        sa.Column("id", uuid, primary_key=True),
        _fk("source_id", "regulatory_sources", nullable=False, ondelete="CASCADE"),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("publisher_updated_at", ts),
        sa.Column("change_note", sa.Text),
        sa.Column("text", sa.Text, nullable=False),
        sa.Column("fetched_at", ts, server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_source_versions_source_id", "source_versions", ["source_id"])
    op.create_table(
        "knowledge_chunks",
        sa.Column("id", uuid, primary_key=True),
        _fk("source_id", "regulatory_sources", nullable=False, ondelete="CASCADE"),
        sa.Column("key", sa.String(100), nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("heading", sa.String(300), nullable=False),
        sa.Column("body", sa.Text, nullable=False),
        sa.Column("classification", sa.String(40), nullable=False),
        sa.Column("anchor_url", sa.String(500)),
        sa.Column("verified_on", sa.Date, nullable=False),
        sa.Column("superseded_at", ts),
        _fk("created_by", "users"),
        sa.Column("created_at", ts, server_default=sa.func.now(), nullable=False),
        sa.Column("search", postgresql.TSVECTOR,
                  sa.Computed("setweight(to_tsvector('english', heading), 'A') || setweight(to_tsvector('english', body), 'B')", persisted=True)),
        sa.UniqueConstraint("key", "version", name="uq_chunk_version"),
    )
    op.create_index("ix_knowledge_chunks_source_id", "knowledge_chunks", ["source_id"])
    op.create_index("ix_knowledge_chunks_search", "knowledge_chunks", ["search"], postgresql_using="gin")
    op.create_table(
        "regulatory_updates",
        sa.Column("id", uuid, primary_key=True),
        _fk("source_id", "regulatory_sources", nullable=False, ondelete="CASCADE"),
        sa.Column("detected_by", sa.String(20), nullable=False),
        _fk("previous_version_id", "source_versions"), _fk("new_version_id", "source_versions"),
        sa.Column("publication_date", sa.Date), sa.Column("effective_date", sa.Date),
        sa.Column("publisher_note", sa.Text), sa.Column("diff_excerpt", sa.Text), sa.Column("explanation", sa.Text),
        sa.Column("affected_workflows", jsonb, nullable=False), sa.Column("affected_rule_keys", jsonb, nullable=False),
        sa.Column("affected_church_count", sa.Integer),
        sa.Column("status", sa.String(20), nullable=False),
        _fk("reviewed_by", "users"), sa.Column("reviewed_at", ts),
        sa.Column("churches_notified_at", ts), _fk("notified_by", "users"),
        *stamps,
    )
    op.create_index("ix_regulatory_updates_source_id", "regulatory_updates", ["source_id"])
    op.create_table(
        "regulatory_review_flags",
        sa.Column("id", uuid, primary_key=True),
        _fk("organisation_id", "organisations", nullable=False, ondelete="CASCADE"),
        _fk("update_id", "regulatory_updates", nullable=False, ondelete="CASCADE"),
        sa.Column("workflows", jsonb, nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("review_note", sa.Text), _fk("reviewed_by", "users"), sa.Column("reviewed_at", ts),
        sa.Column("created_at", ts, server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("organisation_id", "update_id", name="uq_review_flag"),
    )
    op.create_index("ix_regulatory_review_flags_organisation_id", "regulatory_review_flags", ["organisation_id"])
    op.create_table(
        "assistant_queries",
        sa.Column("id", uuid, primary_key=True),
        _fk("user_id", "users", nullable=False, ondelete="CASCADE"),
        _fk("organisation_id", "organisations"),
        sa.Column("mode", sa.String(20), nullable=False),
        sa.Column("provider", sa.String(40)), sa.Column("model", sa.String(80)),
        sa.Column("question_chars", sa.Integer, nullable=False),
        sa.Column("redactions", jsonb),
        sa.Column("chunk_ids", jsonb, nullable=False), sa.Column("cited_chunk_ids", jsonb, nullable=False),
        sa.Column("dropped_citations", sa.Integer, nullable=False),
        sa.Column("confidence", sa.String(20), nullable=False),
        sa.Column("input_tokens", sa.Integer), sa.Column("output_tokens", sa.Integer),
        sa.Column("request_id", sa.String(120)),
        sa.Column("outcome", sa.String(30), nullable=False),
        sa.Column("created_at", ts, server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_assistant_queries_user_id", "assistant_queries", ["user_id"])
    op.add_column("regulatory_rule_sets", _fk("source_update_id", "regulatory_updates"))

    app_role = os.environ.get("APP_DB_ROLE", "sanctumsure_app")
    for t in REFERENCE:
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
        # Reference data: readable by any signed-in user, changed only by regulatory administrators.
        op.execute(f"CREATE POLICY {t}_read ON {t} FOR SELECT USING (app_is_system() OR app_current_user() IS NOT NULL)")
        op.execute(f"CREATE POLICY {t}_insert ON {t} FOR INSERT WITH CHECK ({REG_ADMIN})")
        op.execute(f"CREATE POLICY {t}_update ON {t} FOR UPDATE USING ({REG_ADMIN}) WITH CHECK ({REG_ADMIN})")
        op.execute(f"GRANT SELECT, INSERT, UPDATE ON {t} TO {app_role}")
    op.execute("ALTER TABLE regulatory_review_flags ENABLE ROW LEVEL SECURITY")
    op.execute("""CREATE POLICY regulatory_review_flags_tenant ON regulatory_review_flags FOR ALL
                  USING (app_can_access_org(organisation_id)) WITH CHECK (app_can_access_org(organisation_id))""")
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON regulatory_review_flags TO {app_role}")
    op.execute("ALTER TABLE assistant_queries ENABLE ROW LEVEL SECURITY")
    op.execute("""CREATE POLICY assistant_queries_read ON assistant_queries FOR SELECT
                  USING (app_is_system() OR user_id = app_current_user()
                         OR app_has_platform_role(ARRAY['platform_super_admin','regulatory_admin']))""")
    op.execute("""CREATE POLICY assistant_queries_insert ON assistant_queries FOR INSERT
                  WITH CHECK (app_is_system() OR user_id = app_current_user())""")
    op.execute(f"GRANT SELECT, INSERT ON assistant_queries TO {app_role}")


def downgrade() -> None:
    op.drop_column("regulatory_rule_sets", "source_update_id")
    for t in ["assistant_queries", "regulatory_review_flags", "regulatory_updates", "knowledge_chunks", "source_versions",
              "regulatory_sources"]:
        op.drop_table(t)
