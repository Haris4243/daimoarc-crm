"""Campaign, sequence, and email variant models for DaimoArc CRM."""
from datetime import datetime
from typing import Optional, List
from uuid import uuid4

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Enum,
    Integer,
    String,
    Text,
    ForeignKey,
)
from sqlalchemy.orm import relationship

from .base import Base, TimestampMixin
from .enums import Niche


class Campaign(Base, TimestampMixin):
    """Email campaign definition."""

    __tablename__ = "campaigns"

    campaign_id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))

    # Basic info
    name = Column(String(200), nullable=False)

    # Filters
    niche_filter = Column(Enum(Niche), nullable=True)
    tier_filter = Column(String(1), nullable=True)  # A/B/C or NULL for all
    language = Column(String(10), default="it", nullable=False)

    # Status
    status = Column(String(50), default="draft", nullable=False)  # draft/active/paused/completed

    # Daily cap override
    daily_cap_override = Column(Integer, nullable=True)

    # Relationships
    sequences = relationship("SequenceStep", back_populates="campaign")
    variants = relationship("EmailVariant", back_populates="campaign")
    outbound_messages = relationship("OutboundMessage", back_populates="campaign")

    __table_args__ = (
        {"sqlite_autoincrement": False},
    )


class SequenceStep(Base, TimestampMixin):
    """Sequence step definition."""

    __tablename__ = "sequence_steps"

    step_id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    campaign_id = Column(String(36), ForeignKey("campaigns.campaign_id"), nullable=False)

    step_number = Column(Integer, nullable=False)  # 1..n
    delay_business_days = Column(Integer, default=0, nullable=False)
    prompt_template_ref = Column(String(100), nullable=True)

    # Relationships
    campaign = relationship("Campaign", back_populates="sequences")

    __table_args__ = (
        {"sqlite_autoincrement": False},
    )


class EmailVariant(Base, TimestampMixin):
    """A/B/C email variant for testing."""

    __tablename__ = "email_variants"

    variant_id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    campaign_id = Column(String(36), ForeignKey("campaigns.campaign_id"), nullable=False)

    step_number = Column(Integer, nullable=False)
    label = Column(String(10), nullable=True)  # A/B/C

    subject_template = Column(String(200), nullable=True)
    opener_style = Column(String(200), nullable=True)
    cta_style = Column(String(200), nullable=True)

    # Active flag
    active = Column(Boolean, default=True)

    # Statistics (counters only - no relationships)
    sends = Column(Integer, default=0)
    replies = Column(Integer, default=0)
    positive_replies = Column(Integer, default=0)

    # Relationships
    campaign = relationship("Campaign", back_populates="variants")