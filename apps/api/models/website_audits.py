"""Website audit model for DaimoArc CRM."""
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
    JSON,
    Text,
    ForeignKey,
    Float,
)
from sqlalchemy.orm import relationship

from .base import Base, TimestampMixin



class WebsiteAudit(Base, TimestampMixin):
    """Website audit record for a company."""

    __tablename__ = "website_audits"

    audit_id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    company_id = Column(String(36), ForeignKey("companies.company_id"), nullable=False)

    # Timing
    audited_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    # HTTP results
    reachable = Column(Boolean, nullable=True)
    final_url = Column(String(500), nullable=True)
    http_status = Column(Integer, nullable=True)
    https_present = Column(Boolean, nullable=True)
    ttfb_ms = Column(Integer, nullable=True)  # time to first byte
    page_weight_kb = Column(Integer, nullable=True)
    request_count = Column(Integer, nullable=True)

    # HTML analysis
    has_viewport_meta = Column(Boolean, nullable=True)
    mobile_friendly_guess = Column(Boolean, nullable=True)
    responsive_signals = Column(Boolean, nullable=True)
    uses_tables_for_layout = Column(Boolean, nullable=True)
    uses_flash_or_obsolete_tech = Column(Boolean, nullable=True)

    # CMS/Blog/Builder detection
    cms_detected = Column(String(100), nullable=True)
    cms_version_outdated = Column(Boolean, nullable=True)
    builder_detected = Column(String(100), nullable=True)
    copyright_year_found = Column(Integer, nullable=True)
    last_modified_hint = Column(String, nullable=True)

    # Content analysis
    has_title = Column(Boolean, nullable=True)
    has_meta_description = Column(Boolean, nullable=True)
    has_h1 = Column(Boolean, nullable=True)
    has_contact_form = Column(Boolean, nullable=True)
    has_booking_or_ecommerce = Column(Boolean, nullable=True)
    has_phone_click_to_call = Column(Boolean, nullable=True)
    has_whatsapp_link = Column(Boolean, nullable=True)
    has_schema_org = Column(Boolean, nullable=True)
    broken_links_sample_count = Column(Integer, nullable=True)

    # Quality score and tags
    site_quality_score = Column(Integer, nullable=True)  # 0-100
    weakness_tags = Column(JSON, nullable=True)  # list of strings
    audit_notes = Column(Text, nullable=True)

    # Relationships
    company = relationship("Company", back_populates="website_audits")