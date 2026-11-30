"""Suppression list model for DaimoArc CRM."""
from datetime import datetime
from typing import Optional
from uuid import uuid4

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    String,
    ForeignKey,
    Index,
)
from sqlalchemy.orm import relationship

from .base import Base, TimestampMixin



class SuppressionList(Base, TimestampMixin):
    """Permanent suppression list - never deleted, only added to."""

    __tablename__ = "suppression_list"

    suppression_id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))

    # Email (lowercased, indexed)
    email = Column(String(255), nullable=False, index=True)

    # Domain-level suppression (nullable)
    domain = Column(String(255), nullable=True, index=True)

    # Reason for suppression
    reason = Column(String(100), nullable=False)  # unsubscribe/bounce_hard/complaint_words/manual

    added_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    source_message_id = Column(String(255), nullable=True)

    # Company reference (optional)
    company_id = Column(String(36), ForeignKey("companies.company_id"), nullable=True)

    # Relationships
    company = relationship("Company", back_populates="suppression_entries")

    __table_args__ = (
        Index("ix_suppression_email", "email"),
        Index("ix_suppression_domain", "domain"),
    )