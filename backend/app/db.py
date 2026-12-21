"""Database engine and tenant-scoped sessions.

Every API request runs as the low-privilege ``sanctumsure_app`` role. At the
start of *every* transaction the session binds ``app.user_id`` (and the
``app.system`` flag for trusted internal operations) with ``SET LOCAL``
semantics, so PostgreSQL Row-Level Security decides which tenant rows are
visible. Application filters are a convenience, not the control.
"""
from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    pass


engine = create_engine(get_settings().database_url, pool_pre_ping=True, future=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@event.listens_for(Session, "after_begin")
def _bind_tenant(session: Session, transaction, connection) -> None:  # noqa: ANN001
    uid = session.info.get("user_id")
    system = session.info.get("system", False)
    connection.execute(text("SELECT set_config('app.user_id', :u, true), set_config('app.system', :s, true)"),
                       {"u": str(uid) if uid else "", "s": "on" if system else "off"})


def user_session(user_id: UUID | None) -> Session:
    db = SessionLocal()
    db.info["user_id"] = user_id
    db.info["system"] = False
    return db


@contextmanager
def system_session() -> Iterator[Session]:
    """Session for trusted internal operations only: sign-up, credential checks,
    invitation acceptance, seeding and schedulers. Never exposed to request data
    without the calling code applying its own checks."""
    db = SessionLocal()
    db.info["user_id"] = None
    db.info["system"] = True
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
