"""Phase 8: encrypted MFA secrets, second-factor flag kept across session refreshes.

Revision ID: 0009
Revises: 0008
"""
import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("users", "mfa_secret", type_=sa.String(255), existing_type=sa.String(64))
    op.add_column("refresh_tokens", sa.Column("mfa", sa.Boolean(), nullable=False, server_default="false"))
    # Sign-in history is append-only for the application.
    import os
    app_role = os.environ.get("APP_DB_ROLE", "sanctumsure_app")
    op.execute(f"REVOKE UPDATE, DELETE ON login_events FROM {app_role}")
    from app.security.crypto import PREFIX, encrypt_field
    conn = op.get_bind()
    rows = conn.execute(sa.text("SELECT id, mfa_secret FROM users WHERE mfa_secret IS NOT NULL")).all()
    for uid, secret in rows:
        if not secret.startswith(PREFIX):
            conn.execute(sa.text("UPDATE users SET mfa_secret = :s WHERE id = :i"),
                         {"s": encrypt_field(secret, "mfa_secret"), "i": uid})


def downgrade() -> None:
    import os
    op.execute(f"GRANT UPDATE ON login_events TO {os.environ.get('APP_DB_ROLE', 'sanctumsure_app')}")
    from app.security.crypto import decrypt_field
    conn = op.get_bind()
    for uid, secret in conn.execute(sa.text("SELECT id, mfa_secret FROM users WHERE mfa_secret IS NOT NULL")).all():
        conn.execute(sa.text("UPDATE users SET mfa_secret = :s WHERE id = :i"), {"s": decrypt_field(secret, "mfa_secret"), "i": uid})
    op.drop_column("refresh_tokens", "mfa")
    op.alter_column("users", "mfa_secret", type_=sa.String(64), existing_type=sa.String(255))
