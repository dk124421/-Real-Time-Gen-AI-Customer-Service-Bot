"""Pytest configuration and shared fixtures for database, security, and settings."""

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.core.config import Settings
from src.core.database import Base


@pytest.fixture(scope="session")
def test_settings(tmp_path_factory):
    temp_dir = tmp_path_factory.mktemp("test_app_data")
    settings = Settings(
        app_env="testing",
        debug=True,
        database_url="sqlite:///:memory:",
        documents_dir=temp_dir / "documents",
        quarantine_dir=temp_dir / "quarantine",
        uploads_dir=temp_dir / "uploads",
        vector_store_dir=temp_dir / "vector_store",
        maintenance_window_start="02:00",
        maintenance_window_end="04:00",
        retry_intervals_minutes=[15, 30, 60],
    )
    settings.resolve_paths()
    return settings


@pytest.fixture(scope="function")
def db_session():
    """Create a fresh in-memory SQLite database session for each test."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = session_factory()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)
