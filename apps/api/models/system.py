"""System models: Settings, LlmUsage, SystemEvent, JobRun for DaimoArc CRM."""
from datetime import datetime
from typing import Optional, Dict, Any
from uuid import uuid4

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    String,
    Integer,
    Text,
    JSON,
)
from sqlalchemy.orm import relationship, declared_attr

from .base import Base, TimestampMixin


class Settings(Base):
    """System settings key/value store with types."""

    __tablename__ = "settings"

    key = Column(String(100), primary_key=True)
    value = Column(Text, nullable=True)
    type = Column(String(20), default="string", nullable=False)  # string, int, bool, json
    description = Column(String(500), nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class LlmUsage(Base, TimestampMixin):
    """LLM usage tracking."""

    __tablename__ = "llm_usage"

    usage_id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))

    provider = Column(String(50), nullable=False)  # gemini, groq, openrouter, ollama
    model = Column(String(100), nullable=False)
    tokens = Column(Integer, nullable=False)
    calls = Column(Integer, nullable=False)
    date = Column(DateTime, nullable=False)


class SystemEvent(Base, TimestampMixin):
    """System event log."""

    __tablename__ = "system_events"

    event_id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))

    # Event tracking
    event_type = Column(String(100), nullable=False)

    level = Column(String(20), default="info", nullable=False)
    component = Column(String(100), nullable=False)
    message = Column(String(1000), nullable=False)
    context = Column(JSON, nullable=True)


class JobRun(Base, TimestampMixin):
    """Job run history."""

    __tablename__ = "job_runs"

    job_id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))

    job_name = Column(String(100), nullable=False)
    started_at = Column(DateTime, nullable=False)
    finished_at = Column(DateTime, nullable=True)
    status = Column(String(20), nullable=False)
    exit_code = Column(Integer, nullable=True)
    error_message = Column(Text, nullable=True)
    duration_ms = Column(Integer, nullable=True)


class User(Base, TimestampMixin):
    """Single-user authentication for solo operator."""

    __tablename__ = "users"

    _id = Column("id", String(36), primary_key=True, default=lambda: str(uuid4()))

    # Auth fields
    email = Column(String(255), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)

    # Profile
    name = Column(String(100), nullable=True)
    full_name = Column(String(255), nullable=True)
    is_active = Column(Boolean, default=True)
    is_admin = Column(Boolean, default=True)

    # TOTP (optional 2FA)
    totp_secret = Column(String(32), nullable=True)
    totp_enabled = Column(Boolean, default=False)

    # Session tracking
    last_login_at = Column(DateTime, nullable=True)
    failed_login_attempts = Column(Integer, default=0)
    locked_until = Column(DateTime, nullable=True)
    is_deleted = Column(Boolean, default=False)

    @property
    def user_id(self) -> str:
        """Alias for id for backward compatibility."""
        return self._id

    @property
    def id(self) -> str:
        """Primary key accessor."""
        return self._id


class UserSession(Base, TimestampMixin):
    """User session for authentication."""

    __tablename__ = "user_sessions"

    _id = Column("id", String(36), primary_key=True, default=lambda: str(uuid4()))

    # Session fields
    user_id = Column(String(36), nullable=False, index=True)
    session_token = Column(String(255), unique=True, nullable=False, index=True)
    expires_at = Column(DateTime, nullable=False)
    ip_address = Column(String(45), nullable=True)
    user_agent = Column(String(500), nullable=True)
    is_revoked = Column(Boolean, default=False)

    @property
    def session_id(self) -> str:
        """Alias for id."""
        return self._id

    @property
    def id(self) -> str:
        """Primary key accessor."""
        return self._id