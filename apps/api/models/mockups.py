"""Mockup models for DaimoArc CRM."""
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
    ForeignKey,
    Float,
)
from sqlalchemy.orm import relationship

from .base import Base, TimestampMixin


class Mockup(Base, TimestampMixin):
    """Demo mockup page for a lead."""

    __tablename__ = "mockups"

    mockup_id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    slug = Column(String(32), unique=True, nullable=False, index=True)  # random, unguessable
    company_id = Column(String(36), ForeignKey("companies.company_id"), nullable=False)

    # Template info
    niche_template = Column(String(50), nullable=False)  # trades/beauty/restaurant/shop/clinic

    # Generation
    generated_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    expires_at = Column(DateTime, nullable=False)  # default +30 days
    status = Column(String(50), default="active", nullable=False)  # active/expired/deleted

    # File path (relative to storage)
    html_path = Column(String(500), nullable=False)

    # Visit tracking
    visit_count = Column(Integer, default=0)
    first_visit_at = Column(DateTime, nullable=True)
    last_visit_at = Column(DateTime, nullable=True)

    # Relationships
    company = relationship("Company", back_populates="mockups")
    visits = relationship("MockupVisit", back_populates="mockup", cascade="all, delete-orphan")
    variants = relationship("MockupVariant", back_populates="mockup", cascade="all, delete-orphan")
    approvals = relationship("MockupApproval", back_populates="mockup", cascade="all, delete-orphan")


class MockupVisit(Base, TimestampMixin):
    """Mockup visit tracking."""

    __tablename__ = "mockup_visits"

    visit_id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    mockup_id = Column(String(36), ForeignKey("mockups.mockup_id"), nullable=False)
    variant_id = Column(String(36), ForeignKey("mockup_variants.variant_id"), nullable=True)

    visited_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    ip_hash = Column(String(64), nullable=False)  # salted hash, never raw IP
    ua_class = Column(String(20), nullable=True)  # mobile/desktop/bot
    referrer = Column(String(500), nullable=True)  # Referring URL

    # Relationships
    mockup = relationship("Mockup", back_populates="visits")
    variant = relationship("MockupVariant", back_populates="visits")


class MockupVariant(Base, TimestampMixin):
    """A/B test variant of a mockup."""

    __tablename__ = "mockup_variants"

    variant_id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    mockup_id = Column(String(36), ForeignKey("mockups.mockup_id"), nullable=False)
    name = Column(String(10), nullable=False)  # A, B, C
    html_path = Column(String(500), nullable=False)
    changes_json = Column(JSON, nullable=True)  # What changed from base
    is_winner = Column(Boolean, default=False)
    visit_count = Column(Integer, default=0)
    conversion_count = Column(Integer, default=0)

    mockup = relationship("Mockup", back_populates="variants")
    visits = relationship("MockupVisit", back_populates="variant")


class MockupApproval(Base, TimestampMixin):
    """Approval workflow record."""

    __tablename__ = "mockup_approvals"

    approval_id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    mockup_id = Column(String(36), ForeignKey("mockups.mockup_id"), nullable=False)
    status = Column(String(20), default="pending", nullable=False)  # pending/approved/rejected/changes_requested
    requested_by = Column(String(36), ForeignKey("users.id"), nullable=True)
    reviewed_by = Column(String(36), ForeignKey("users.id"), nullable=True)
    reviewed_at = Column(DateTime, nullable=True)
    feedback = Column(Text, nullable=True)
    requested_changes = Column(JSON, nullable=True)  # list of strings

    mockup = relationship("Mockup", back_populates="approvals")
    requester = relationship("User", foreign_keys=[requested_by])
    reviewer = relationship("User", foreign_keys=[reviewed_by])