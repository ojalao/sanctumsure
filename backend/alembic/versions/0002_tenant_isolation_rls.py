"""Tenant isolation: row-level security, organisation paths, grants.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-21

The API connects as APP_DB_ROLE (default sanctumsure_app), which is not the table
owner and has no BYPASSRLS. Every request sets app.user_id for its transaction.
Access to an organisation is resolved by app_can_access_org(), which honours
cascading (hierarchical) memberships and membership expiry.
"""
import os

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

APP_ROLE = os.environ.get("APP_DB_ROLE", "sanctumsure_app")

ORG_SCOPED = ["church_profiles", "trustees", "financial_years", "registration_assessments", "invitations"]


def upgrade() -> None:
    op.execute("""
    CREATE OR REPLACE FUNCTION app_current_user() RETURNS uuid LANGUAGE sql STABLE AS $$
      SELECT NULLIF(current_setting('app.user_id', true), '')::uuid
    $$;
    CREATE OR REPLACE FUNCTION app_is_system() RETURNS boolean LANGUAGE sql STABLE AS $$
      SELECT coalesce(current_setting('app.system', true), 'off') = 'on'
    $$;

    -- SECURITY DEFINER: runs as the owner (not subject to RLS) so policies can
    -- consult memberships without recursion. search_path is pinned.
    CREATE OR REPLACE FUNCTION app_can_access_org(target uuid) RETURNS boolean
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
      SELECT app_is_system() OR EXISTS (
        SELECT 1
        FROM memberships m
        JOIN organisations mo ON mo.id = m.organisation_id
        JOIN organisations t ON t.id = target
        JOIN users u ON u.id = m.user_id
        WHERE m.user_id = app_current_user()
          AND u.status = 'active'
          AND m.status = 'active'
          AND (m.expires_at IS NULL OR m.expires_at > now())
          AND (m.organisation_id = target OR (m.cascades AND t.path LIKE mo.path || '%'))
      )
    $$;

    -- Path-based variant used by the organisations table itself, so a newly
    -- inserted row (not yet visible to a lookup) can be checked from NEW.path.
    CREATE OR REPLACE FUNCTION app_can_access_path(oid uuid, opath text) RETURNS boolean
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
      SELECT app_is_system() OR EXISTS (
        SELECT 1
        FROM memberships m
        JOIN organisations mo ON mo.id = m.organisation_id
        JOIN users u ON u.id = m.user_id
        WHERE m.user_id = app_current_user()
          AND u.status = 'active'
          AND m.status = 'active'
          AND (m.expires_at IS NULL OR m.expires_at > now())
          AND (m.organisation_id = oid OR (m.cascades AND opath LIKE mo.path || '%'))
      )
    $$;

    CREATE OR REPLACE FUNCTION app_has_platform_role(roles text[]) RETURNS boolean
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
      SELECT EXISTS (
        SELECT 1 FROM memberships m JOIN organisations o ON o.id = m.organisation_id
        JOIN users u ON u.id = m.user_id
        WHERE m.user_id = app_current_user() AND o.type = 'platform' AND m.status = 'active'
          AND u.status = 'active'
          AND (m.expires_at IS NULL OR m.expires_at > now()) AND m.role = ANY(roles))
    $$;

    CREATE OR REPLACE FUNCTION app_user_visible(uid uuid) RETURNS boolean
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
      SELECT app_is_system() OR uid = app_current_user() OR EXISTS (
        SELECT 1 FROM memberships m WHERE m.user_id = uid AND app_can_access_org(m.organisation_id))
    $$;

    -- Materialised organisation path maintenance.
    CREATE OR REPLACE FUNCTION org_set_path() RETURNS trigger LANGUAGE plpgsql
    SECURITY DEFINER SET search_path = public, pg_temp AS $$
    DECLARE parent_path text; old_path text;
    BEGIN
      IF NEW.parent_id IS NULL THEN
        parent_path := '/';
      ELSE
        SELECT path INTO parent_path FROM organisations WHERE id = NEW.parent_id;
        IF parent_path IS NULL THEN RAISE EXCEPTION 'parent organisation not found'; END IF;
        IF TG_OP = 'UPDATE' AND parent_path LIKE OLD.path || '%' THEN
          RAISE EXCEPTION 'cannot move an organisation beneath itself';
        END IF;
      END IF;
      old_path := CASE WHEN TG_OP = 'UPDATE' THEN OLD.path ELSE NULL END;
      NEW.path := parent_path || NEW.id::text || '/';
      IF TG_OP = 'UPDATE' AND old_path IS DISTINCT FROM NEW.path THEN
        UPDATE organisations SET path = NEW.path || substr(path, length(old_path) + 1)
         WHERE path LIKE old_path || '%' AND id <> NEW.id;
      END IF;
      RETURN NEW;
    END $$;
    CREATE TRIGGER trg_org_path_ins BEFORE INSERT ON organisations FOR EACH ROW EXECUTE FUNCTION org_set_path();
    CREATE TRIGGER trg_org_path_upd BEFORE UPDATE OF parent_id ON organisations FOR EACH ROW EXECUTE FUNCTION org_set_path();
    CREATE INDEX ix_organisations_path ON organisations (path text_pattern_ops);

    -- Separation of duties for regulatory rule approval.
    ALTER TABLE regulatory_rule_sets ADD CONSTRAINT ck_rule_approver_differs
      CHECK (approved_by IS NULL OR proposed_by IS NULL OR approved_by <> proposed_by);
    """)

    # Enable RLS on every table holding tenant or personal data.
    for t in ["organisations", "users", "memberships", "refresh_tokens", "login_events", "audit_logs",
              "notifications", "outbox_messages", "regulatory_rule_sets", "regulatory_rules", *ORG_SCOPED]:
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")

    op.execute("""
    CREATE POLICY org_select ON organisations FOR SELECT USING (app_can_access_path(id, path));
    CREATE POLICY org_insert ON organisations FOR INSERT
      WITH CHECK (app_is_system() OR (parent_id IS NOT NULL AND app_can_access_org(parent_id)));
    CREATE POLICY org_update ON organisations FOR UPDATE USING (app_can_access_path(id, path))
      WITH CHECK (app_can_access_path(id, path));

    CREATE POLICY users_select ON users FOR SELECT USING (app_user_visible(id));
    CREATE POLICY users_insert ON users FOR INSERT WITH CHECK (app_is_system());
    CREATE POLICY users_update ON users FOR UPDATE
      USING (app_is_system() OR id = app_current_user() OR app_has_platform_role(ARRAY['platform_super_admin']));

    CREATE POLICY mem_select ON memberships FOR SELECT
      USING (app_is_system() OR user_id = app_current_user() OR app_can_access_org(organisation_id));
    CREATE POLICY mem_write ON memberships FOR INSERT WITH CHECK (app_can_access_org(organisation_id));
    CREATE POLICY mem_update ON memberships FOR UPDATE USING (app_can_access_org(organisation_id))
      WITH CHECK (app_can_access_org(organisation_id));
    CREATE POLICY mem_delete ON memberships FOR DELETE USING (app_can_access_org(organisation_id));

    CREATE POLICY rt_all ON refresh_tokens FOR ALL USING (app_is_system() OR user_id = app_current_user())
      WITH CHECK (app_is_system() OR user_id = app_current_user());

    CREATE POLICY le_select ON login_events FOR SELECT USING (app_is_system() OR app_user_visible(user_id));
    CREATE POLICY le_insert ON login_events FOR INSERT WITH CHECK (app_is_system());

    CREATE POLICY audit_select ON audit_logs FOR SELECT USING (
      app_is_system()
      OR (organisation_id IS NOT NULL AND app_can_access_org(organisation_id))
      OR (organisation_id IS NULL AND (actor_user_id = app_current_user()
          OR app_has_platform_role(ARRAY['platform_super_admin','platform_support_admin']))));
    CREATE POLICY audit_insert ON audit_logs FOR INSERT
      WITH CHECK (app_is_system() OR organisation_id IS NULL OR app_can_access_org(organisation_id));

    CREATE POLICY notif_select ON notifications FOR SELECT USING (user_id = app_current_user() OR app_is_system());
    CREATE POLICY notif_update ON notifications FOR UPDATE USING (user_id = app_current_user());
    CREATE POLICY notif_insert ON notifications FOR INSERT
      WITH CHECK (app_is_system() OR organisation_id IS NULL OR app_can_access_org(organisation_id));

    CREATE POLICY outbox_insert ON outbox_messages FOR INSERT
      WITH CHECK (app_is_system() OR organisation_id IS NULL OR app_can_access_org(organisation_id));
    CREATE POLICY outbox_select ON outbox_messages FOR SELECT
      USING (app_is_system() OR app_has_platform_role(ARRAY['platform_super_admin','platform_support_admin'])
             OR (organisation_id IS NOT NULL AND app_can_access_org(organisation_id)));

    CREATE POLICY rules_sets_select ON regulatory_rule_sets FOR SELECT USING (true);
    CREATE POLICY rules_sets_write ON regulatory_rule_sets FOR INSERT
      WITH CHECK (app_is_system() OR app_has_platform_role(ARRAY['regulatory_admin','platform_super_admin']));
    CREATE POLICY rules_sets_update ON regulatory_rule_sets FOR UPDATE
      USING (app_is_system() OR app_has_platform_role(ARRAY['regulatory_admin','platform_super_admin']));
    CREATE POLICY rules_select ON regulatory_rules FOR SELECT USING (true);
    CREATE POLICY rules_write ON regulatory_rules FOR ALL
      USING (app_is_system() OR app_has_platform_role(ARRAY['regulatory_admin','platform_super_admin']))
      WITH CHECK (app_is_system() OR app_has_platform_role(ARRAY['regulatory_admin','platform_super_admin']));
    """)
    for t in ORG_SCOPED:
        op.execute(f"""CREATE POLICY {t}_tenant ON {t} FOR ALL USING (app_can_access_org(organisation_id))
                       WITH CHECK (app_can_access_org(organisation_id))""")

    op.execute(f"""
    GRANT USAGE ON SCHEMA public TO {APP_ROLE};
    GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {APP_ROLE};
    REVOKE UPDATE, DELETE ON audit_logs FROM {APP_ROLE};
    REVOKE DELETE ON organisations, users, registration_assessments, regulatory_rule_sets, login_events FROM {APP_ROLE};
    REVOKE ALL ON alembic_version FROM {APP_ROLE};
    GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO {APP_ROLE};
    """)


def downgrade() -> None:
    op.execute("""
    DO $$ DECLARE p record; BEGIN
      FOR p IN SELECT policyname, tablename FROM pg_policies WHERE schemaname = 'public' LOOP
        EXECUTE format('DROP POLICY %I ON %I', p.policyname, p.tablename);
      END LOOP;
    END $$;
    """)
    for t in ["organisations", "users", "memberships", "refresh_tokens", "login_events", "audit_logs",
              "notifications", "outbox_messages", "regulatory_rule_sets", "regulatory_rules", *ORG_SCOPED]:
        op.execute(f"ALTER TABLE {t} DISABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE regulatory_rule_sets DROP CONSTRAINT IF EXISTS ck_rule_approver_differs")
    op.execute("DROP INDEX IF EXISTS ix_organisations_path")
    op.execute(f"REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {APP_ROLE}")
    op.execute("""
    DROP TRIGGER IF EXISTS trg_org_path_ins ON organisations;
    DROP TRIGGER IF EXISTS trg_org_path_upd ON organisations;
    DROP FUNCTION IF EXISTS org_set_path CASCADE;
    DROP FUNCTION IF EXISTS app_user_visible CASCADE;
    DROP FUNCTION IF EXISTS app_can_access_path CASCADE;
    DROP FUNCTION IF EXISTS app_has_platform_role CASCADE;
    DROP FUNCTION IF EXISTS app_can_access_org CASCADE;
    DROP FUNCTION IF EXISTS app_is_system CASCADE;
    DROP FUNCTION IF EXISTS app_current_user CASCADE;
    """)
