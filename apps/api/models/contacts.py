"""Contact model for DaimoArc CRM."""
from datetime import datetime
from typing import Optional
from uuid import uuid4

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Enum,
    ForeignKey,
    String,
    Integer,
    Text,
    Index,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from .base import Base, TimestampMixin
from .enums import EmailType, EmailSource, ContactRole


class Contact(Base, TimestampMixin):
    """Contact record for company representatives."""

    __tablename__ = "contacts"

    contact_id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    company_id = Column(String(36), ForeignKey("companies.company_id"), nullable=False)

    # Contact person info
    first_name = Column(String(100), nullable=True)
    last_name = Column(String(100), nullable=True)
    role = Column(Enum(ContactRole), nullable=True)
    is_primary = Column(Boolean, default=False)

    # Email
    email = Column(String(255), nullable=True)
    email_type = Column(Enum(EmailType), nullable=True)
    email_source = Column(Enum(EmailSource), nullable=True)
    email_source_url = Column(String(500), nullable=True)
    email_confidence = Column(Integer, nullable=True)  # 0-100

    # Email validation fields
    validation_syntax_ok = Column(Boolean, nullable=True)
    is_disposable = Column(Boolean, nullable=True)
    is_role = Column(Boolean, nullable=True)
    mx_found = Column(Boolean, nullable=True)
    domain_matches_site = Column(Boolean, nullable=True)
    verification_status = Column(String(50), nullable=True)  # valid/risky/invalid/unknown
    verified_at = Column(DateTime, nullable=True)
    bounced = Column(Boolean, default=False)
    bounce_type = Column(String(50), nullable=True)  # hard/soft
    bounced_at = Column(DateTime, nullable=True)

    # Phone
    phone_e164 = Column(String(20), nullable=True)
    is_mobile = Column(Boolean, nullable=True)

    # Suppressions
    unsubscribed = Column(Boolean, default=False)
    unsubscribed_at = Column(DateTime, nullable=True)
    do_not_contact = Column(Boolean, default=False)
    suppression_reason = Column(String(100), nullable=True)

    # Relationships
    company = relationship("Company", back_populates="contacts")

    __table_args__ = (
        Index("ix_contacts_email", "email"),
        Index("ix_contacts_company", "company_id"),
        UniqueConstraint("company_id", "email", name="uq_contact_company_email"),
    )