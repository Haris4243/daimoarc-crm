"""Outbound message model for DaimoArc CRM."""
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
from .enums import MessageStatus


class OutboundMessage(Base, TimestampMixin):
    """Outbound email message record."""

    __tablename__ = "outbound_messages"

    message_id = Column(String(255), primary_key=True)  # RFC Message-ID

    company_id = Column(String(36), ForeignKey("companies.company_id"), nullable=True)
    contact_id = Column(String(36), ForeignKey("contacts.contact_id"), nullable=True)
    campaign_id = Column(String(36), ForeignKey("campaigns.campaign_id"), nullable=True)

    # Sequence info
    sequence_step = Column(Integer, nullable=True)
    variant_id = Column(String(36), nullable=True)

    # Status
    status = Column(Enum(MessageStatus), default=MessageStatus.DRAFT)

    # Content
    subject_it = Column(String(200), nullable=True)
    body_it = Column(Text, nullable=True)
    body_en = Column(Text, nullable=True)
    qa_passed = Column(Boolean, default=False)
    qa_report_json = Column(JSON, nullable=True)
    llm_provider = Column(String(50), nullable=True)
    llm_model = Column(String(100), nullable=True)

    # Scheduling
    scheduled_for = Column(DateTime, nullable=True)
    sent_at = Column(DateTime, nullable=True)
    smtp_response = Column(String(500), nullable=True)
    in_reply_to = Column(String(255), nullable=True)
    references_header = Column(String(500), nullable=True)

    # Mockup link
    mockup_url = Column(String(500), nullable=True)

    # Relationships
    company = relationship("Company", back_populates="outbound_messages")
    contact = relationship("Contact")
    campaign = relationship("Campaign", back_populates="outbound_messages")