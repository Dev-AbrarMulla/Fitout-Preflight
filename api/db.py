"""Database engine and sessions. SQLite by default (DATABASE_URL)."""
from collections.abc import Iterator

from sqlmodel import Session, SQLModel, create_engine

from api.config import settings

_connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
engine = create_engine(settings.database_url, connect_args=_connect_args)


def init_db() -> None:
    """Create any missing tables. Safe to call on every start-up."""
    from api import models  # noqa: F401  (registers the tables)

    SQLModel.metadata.create_all(engine)


def get_session() -> Iterator[Session]:
    """FastAPI dependency: one session per request."""
    with Session(engine) as session:
        yield session
