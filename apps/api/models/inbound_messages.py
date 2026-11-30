"""Inbound message model for DaimoArc CRM."""
from datetime import datetime
from typing import Optional, Dict, Any
from uuid import uuid4

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Enum,
    Integer,
    String,
    Text,
    JSON,
    ForeignKey,
)
from sqlalchemy.orm import relationship

from .base import Base, TimestampMixin
from .enums import Classification


class InboundMessage(Base, TimestampMixin):
    """Inbound email reply record."""

    __tablename__ = "inbound_messages"

    inbound_id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    message_id = Column(String(255), nullable=True)
    in_reply_to = Column(String(255), nullable=True)
    references_header = Column(String(500), nullable=True)

    from_email = Column(String(255), nullable=False)
    subject = Column(String(200), nullable=True)
    body_text = Column(Text, nullable=True)
    body_en = Column(Text, nullable=True)

    received_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    # Matching
    matched_company_id = Column(String(36), ForeignKey("companies.company_id"), nullable=True)
    matched_contact_id = Column(String(36), ForeignKey("contacts.contact_id"), nullable=True)

    # Auto-reply detection
    is_auto_reply = Column(Boolean, default=False)
    is_bounce_dsn = Column(Boolean, default=False)

    # Classification
    classification = Column(Enum(Classification), nullable=True)
    classification_confidence = Column(Integer, nullable=True)
    handled = Column(Boolean, default=False)

    # Suggested reply
    suggested_reply_it = Column(Text, nullable=True)
    suggested_reply_en = Column(Text, nullable=True)

    # Relationships
    company = relationship("Company", back_populates="inbound_messages")