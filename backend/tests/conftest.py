from __future__ import annotations

import os
from pathlib import Path

import pytest
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings, load_age_defaults, load_safety_rules
from app.core.database import Base, make_engine


@pytest.fixture()
def db_engine(tmp_path: Path):
    test_db_url = os.getenv("TEST_DATABASE_URL")
    if test_db_url:
        engine = make_engine(test_db_url)
        import app.models  # noqa: F401

        Base.metadata.drop_all(bind=engine)
        Base.metadata.create_all(bind=engine)
        try:
            yield engine
        finally:
            Base.metadata.drop_all(bind=engine)
            engine.dispose()
    else:
        db_file = tmp_path / "test_safenest.sqlite3"
        engine = make_engine(f"sqlite:///{db_file}")
        import app.models  # noqa: F401

        Base.metadata.create_all(bind=engine)
        try:
            yield engine
        finally:
            Base.metadata.drop_all(bind=engine)
            engine.dispose()


@pytest.fixture()
def db_session(db_engine):
    session_factory = sessionmaker(bind=db_engine, autoflush=False, autocommit=False, expire_on_commit=False)
    session = session_factory()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture(autouse=True)
def _reset_caches():
    get_settings.cache_clear()
    load_safety_rules.cache_clear()
    load_age_defaults.cache_clear()
    yield
    get_settings.cache_clear()
    load_safety_rules.cache_clear()
    load_age_defaults.cache_clear()
