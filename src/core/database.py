"""Relational database models and session management using SQLAlchemy."""

from datetime import datetime, timezone
import json
import uuid
from typing import Generator
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    create_engine,
)
from sqlalchemy.orm import declarative_base, relationship, sessionmaker, Session

from src.core.config import get_settings

Base = declarative_base()


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class DocumentRecord(Base):
    """Catalog of all managed knowledge base documents."""

    __tablename__ = "documents"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    filename = Column(String(255), nullable=False)
    file_path = Column(String(512), nullable=False)
    file_hash = Column(String(64), nullable=False, unique=True, index=True)
    status = Column(
        String(32), default="active", index=True
    )  # active, quarantined, archived
    is_quarantined = Column(Boolean, default=False, index=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    versions = relationship(
        "DocumentVersion", back_populates="document", cascade="all, delete-orphan"
    )


class DocumentVersion(Base):
    """Versioned releases and policy metadata for documents."""

    __tablename__ = "document_versions"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    document_id = Column(
        String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )
    version_tag = Column(
        String(32), nullable=False, index=True
    )  # e.g., v1.0, v1.1
    product = Column(String(128), default="General", index=True)
    region = Column(String(64), default="Global", index=True)
    access_level = Column(
        String(32), default="public", index=True
    )  # public, internal, confidential
    effective_date = Column(DateTime(timezone=True), nullable=True)
    expiry_date = Column(DateTime(timezone=True), nullable=True)
    is_active = Column(Boolean, default=True, index=True)
    content_summary = Column(Text, nullable=True)
    chunk_count = Column(Integer, default=0)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    document = relationship("DocumentRecord", back_populates="versions")


class QuarantineRecord(Base):
    """Audit log of rejected or quarantined files."""

    __tablename__ = "quarantine_records"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    filename = Column(String(255), nullable=False)
    file_hash = Column(String(64), nullable=True, index=True)
    quarantine_path = Column(String(512), nullable=True)
    reason = Column(String(255), nullable=False)  # corrupt, injection, unsupported
    details = Column(Text, nullable=True)
    quarantined_at = Column(DateTime(timezone=True), default=utcnow)


class QualityTestRun(Base):
    """Quality gate benchmark history prior to KB release."""

    __tablename__ = "quality_test_runs"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    version_tag = Column(String(32), nullable=False, index=True)
    total_queries = Column(Integer, default=0)
    accuracy_score = Column(Float, nullable=False)
    grounding_score = Column(Float, nullable=False)
    passed = Column(Boolean, nullable=False, index=True)
    details_json = Column(Text, default="{}")
    executed_at = Column(DateTime(timezone=True), default=utcnow)


class SessionRecord(Base):
    """Customer conversation session state and metadata."""

    __tablename__ = "chat_sessions"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    customer_id = Column(String(128), nullable=True, index=True)
    language = Column(String(16), default="en")
    is_active = Column(Boolean, default=True, index=True)
    summary = Column(Text, nullable=True)
    last_activity_at = Column(
        DateTime(timezone=True), default=utcnow, index=True
    )
    created_at = Column(DateTime(timezone=True), default=utcnow)

    messages = relationship(
        "MessageRecord", back_populates="session", cascade="all, delete-orphan"
    )
    tickets = relationship("TicketRecord", back_populates="session")


class MessageRecord(Base):
    """Individual messages within a conversation session."""

    __tablename__ = "chat_messages"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    session_id = Column(
        String(36), ForeignKey("chat_sessions.id", ondelete="CASCADE"), nullable=False
    )
    role = Column(String(16), nullable=False)  # user, assistant, system
    content = Column(Text, nullable=False)
    language = Column(String(16), default="en")
    sentiment = Column(String(32), default="neutral")  # positive, neutral, negative, etc.
    sentiment_confidence = Column(Float, default=1.0)
    is_flagged_high_risk = Column(Boolean, default=False, index=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    session = relationship("SessionRecord", back_populates="messages")


class TicketRecord(Base):
    """Customer support tickets created from conversations."""

    __tablename__ = "support_tickets"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    ticket_number = Column(String(64), unique=True, nullable=False, index=True)
    session_id = Column(
        String(36), ForeignKey("chat_sessions.id", ondelete="SET NULL"), nullable=True
    )
    customer_name = Column(String(128), nullable=True)
    customer_email = Column(String(128), nullable=True)
    customer_phone = Column(String(64), nullable=True)
    order_id = Column(String(64), nullable=True, index=True)
    product_name = Column(String(128), nullable=True)
    issue_summary = Column(Text, nullable=False)
    evidence_files_json = Column(Text, default="[]")
    priority = Column(String(16), default="P3", index=True)  # P1, P2, P3, P4
    status = Column(
        String(32), default="open", index=True
    )  # open, in_progress, escalated, resolved, closed
    assigned_agent_id = Column(String(64), nullable=True)
    routed_team = Column(String(64), default="general_support")
    sla_hours = Column(Float, default=24.0)
    sla_deadline = Column(DateTime(timezone=True), nullable=True)
    sla_warned = Column(Boolean, default=False)
    sla_breached = Column(Boolean, default=False, index=True)
    handoff_summary = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    resolved_at = Column(DateTime(timezone=True), nullable=True)

    session = relationship("SessionRecord", back_populates="tickets")


class AuditLog(Base):
    """Comprehensive security, operational, and escalation audit log."""

    __tablename__ = "audit_logs"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    event_type = Column(String(64), nullable=False, index=True)
    severity = Column(String(16), default="info", index=True)  # info, warning, error, critical
    details_json = Column(Text, default="{}")
    created_at = Column(DateTime(timezone=True), default=utcnow)


def get_engine(db_url: str = None):
    settings = get_settings()
    url = db_url or settings.database_url
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    return create_engine(url, connect_args=connect_args)


def init_db(engine=None):
    """Initialize database tables."""
    eng = engine or get_engine()
    Base.metadata.create_all(bind=eng)
    return eng


def get_session_factory(engine=None):
    eng = engine or get_engine()
    return sessionmaker(autocommit=False, autoflush=False, bind=eng)


def get_db() -> Generator[Session, None, None]:
    """Database session generator for dependency injection."""
    session_factory = get_session_factory()
    db = session_factory()
    try:
        yield db
    finally:
        db.close()
