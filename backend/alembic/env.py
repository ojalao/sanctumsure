"""Migrations run as the schema owner role (not the RLS-restricted app role)."""
import os

from alembic import context
from sqlalchemy import create_engine

from app.config import get_settings
from app.db import Base
import app.models  # noqa: F401

target_metadata = Base.metadata


def run_migrations_online() -> None:
    url = os.environ.get("MIGRATION_DATABASE_URL") or get_settings().database_owner_url
    engine = create_engine(url)
    with engine.connect() as conn:
        context.configure(connection=conn, target_metadata=target_metadata, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()


run_migrations_online()
