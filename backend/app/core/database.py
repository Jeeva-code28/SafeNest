from __future__ import annotations

from collections.abc import Generator
from functools import lru_cache

from sqlalchemy import Engine, create_engine, event, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    pass


def make_engine(database_url: str) -> Engine:
    is_sqlite = database_url.startswith("sqlite")
    connect_args = {"check_same_thread": False} if is_sqlite else {}
    engine = create_engine(
        database_url,
        connect_args=connect_args,
        pool_pre_ping=not is_sqlite,
        future=True,
    )
    if is_sqlite:
        @event.listens_for(engine, "connect")
        def _enable_sqlite_fk(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()
    return engine


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    return make_engine(get_settings().database_url)


@lru_cache(maxsize=1)
def get_session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), autoflush=False, autocommit=False, expire_on_commit=False)


def _ensure_phase1_schema(target_engine: Engine) -> None:
    """Idempotently add Phase 1 Firebase Auth columns to existing databases."""
    inspector = inspect(target_engine)
    if "users" not in inspector.get_table_names():
        return
    columns = {col["name"]: col for col in inspector.get_columns("users")}
    dialect = target_engine.dialect.name
    with target_engine.begin() as conn:
        if "firebase_uid" not in columns:
            conn.execute(text("ALTER TABLE users ADD COLUMN firebase_uid VARCHAR(128)"))
            conn.execute(
                text(
                    "CREATE UNIQUE INDEX IF NOT EXISTS ix_users_firebase_uid "
                    "ON users (firebase_uid)"
                )
            )
        if dialect == "postgresql" and "password_hash" in columns and not columns["password_hash"]["nullable"]:
            conn.execute(text("ALTER TABLE users ALTER COLUMN password_hash DROP NOT NULL"))


def _ensure_phase2_schema(target_engine: Engine) -> None:
    """Idempotently add Phase 2 onboarding columns to existing databases."""
    inspector = inspect(target_engine)
    tables = set(inspector.get_table_names())
    bool_false = "FALSE" if target_engine.dialect.name == "postgresql" else "0"
    with target_engine.begin() as conn:
        if "users" in tables:
            user_cols = {col["name"] for col in inspector.get_columns("users")}
            if "phone_e164" not in user_cols:
                conn.execute(text("ALTER TABLE users ADD COLUMN phone_e164 VARCHAR(20)"))
            if "phone_verified" not in user_cols:
                conn.execute(
                    text(f"ALTER TABLE users ADD COLUMN phone_verified BOOLEAN NOT NULL DEFAULT {bool_false}")
                )
            if "onboarding_completed" not in user_cols:
                conn.execute(
                    text(f"ALTER TABLE users ADD COLUMN onboarding_completed BOOLEAN NOT NULL DEFAULT {bool_false}")
                )
        if "contacts" in tables:
            contact_cols = {col["name"] for col in inspector.get_columns("contacts")}
            if "phone_verified" not in contact_cols:
                conn.execute(
                    text(f"ALTER TABLE contacts ADD COLUMN phone_verified BOOLEAN NOT NULL DEFAULT {bool_false}")
                )
            if "verified_at" not in contact_cols:
                ts_type = "TIMESTAMP WITH TIME ZONE" if target_engine.dialect.name == "postgresql" else "DATETIME"
                conn.execute(text(f"ALTER TABLE contacts ADD COLUMN verified_at {ts_type}"))


def _ensure_phase3_schema(target_engine: Engine) -> None:
    """Idempotently add Phase 3 alert columns (is_test, lat/lon) to existing DBs."""
    inspector = inspect(target_engine)
    if "alerts" not in inspector.get_table_names():
        return
    bool_false = "FALSE" if target_engine.dialect.name == "postgresql" else "0"
    cols = {col["name"] for col in inspector.get_columns("alerts")}
    with target_engine.begin() as conn:
        if "is_test" not in cols:
            conn.execute(text(f"ALTER TABLE alerts ADD COLUMN is_test BOOLEAN NOT NULL DEFAULT {bool_false}"))
        if "latitude" not in cols:
            conn.execute(text("ALTER TABLE alerts ADD COLUMN latitude FLOAT"))
        if "longitude" not in cols:
            conn.execute(text("ALTER TABLE alerts ADD COLUMN longitude FLOAT"))


def _ensure_phase4_schema(target_engine: Engine) -> None:
    """Idempotently add Phase 4 Test Mode columns to existing DBs."""
    inspector = inspect(target_engine)
    if "replay_sessions" not in inspector.get_table_names():
        return
    bool_true = "TRUE" if target_engine.dialect.name == "postgresql" else "1"
    cols = {col["name"] for col in inspector.get_columns("replay_sessions")}
    with target_engine.begin() as conn:
        if "is_test" not in cols:
            conn.execute(
                text(f"ALTER TABLE replay_sessions ADD COLUMN is_test BOOLEAN NOT NULL DEFAULT {bool_true}")
            )


def init_db(engine: Engine | None = None) -> None:
    # Ensure all ORM models are registered on Base.metadata
    import app.models  # noqa: F401

    target_engine = engine or get_engine()
    Base.metadata.create_all(bind=target_engine)
    _ensure_phase1_schema(target_engine)
    _ensure_phase2_schema(target_engine)
    _ensure_phase3_schema(target_engine)
    _ensure_phase4_schema(target_engine)


def get_db() -> Generator[Session, None, None]:
    session_factory = get_session_factory()
    db = session_factory()
    try:
        yield db
    finally:
        db.close()
