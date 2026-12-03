"""SQLAlchemy database engine, session factory, and declarative base."""

from typing import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy ORM models."""


def _build_engine():
    settings = get_settings()
    connect_args = {}
    if settings.database_url.startswith("sqlite"):
        connect_args["check_same_thread"] = False

    engine = create_engine(
        settings.database_url,
        connect_args=connect_args,
        echo=False,
        future=True,
    )

    if settings.database_url.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.close()

    return engine


engine = _build_engine()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, class_=Session)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency providing a scoped SQLAlchemy session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _ensure_sqlite_columns(target_engine) -> None:
    """Safely add newly introduced columns to existing SQLite tables without dropping data."""
    if not str(target_engine.url).startswith("sqlite"):
        return

    migrations = {
        "call_logs": {
            "campaign_id": "VARCHAR(64)",
            "campaign_item_id": "INTEGER",
            "stt_latency_ms": "FLOAT",
            "gemini_latency_ms": "FLOAT",
            "tts_latency_ms": "FLOAT",
            "total_processing_ms": "FLOAT",
        },
        "campaign_recipients": {
            "retry_history": "JSON DEFAULT '[]'",
        },
        "outbound_campaigns": {
            "scheduled_at": "DATETIME",
        },
    }
    with target_engine.begin() as conn:
        for table, columns in migrations.items():
            existing = {
                row[1]
                for row in conn.exec_driver_sql(f"PRAGMA table_info({table})").fetchall()
            }
            if not existing:
                continue
            for col_name, col_type in columns.items():
                if col_name not in existing:
                    conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_type}")


def init_db() -> None:
    """Create all registered database tables."""
    # Ensure models are imported before metadata.create_all
    from app.models import call_log, campaign, mock_interview, placement, student  # noqa: F401

    Base.metadata.create_all(bind=engine)
    _ensure_sqlite_columns(engine)
