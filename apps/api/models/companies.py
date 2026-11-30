"""Company model for DaimoArc CRM."""
from datetime import datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    JSON,
    String,
    Integer,
    Text,
    UniqueConstraint,
    Index,
)
from sqlalchemy.orm import relationship, foreign

from .base import Base, TimestampMixin
from .enums import (
    CompanyStatus,
    Niche,
    SubNiche,
    MapsStatus,
    WebsiteType,
    WebsiteStatus,
)


class Company(Base, TimestampMixin):
    """Main company/lead record."""

    __tablename__ = "companies"

    company_id = Column("company_id", String(36), primary_key=True, default=lambda: str(uuid4()))

    @property
    def id(self) -> str:
        """Primary key accessor (alias for company_id)."""
        return self.company_id

    # Basic business info
    business_name = Column(String(255), nullable=False)
    legal_name = Column(String(255), nullable=True)
    vat_number = Column(String(20), nullable=True)  # P.IVA
    ateco_code = Column(String(10), nullable=True)

    # Dedupe keys
    google_place_id = Column(String(255), unique=True, nullable=True, index=True)
    maps_url = Column(String(500), nullable=True)
    domain = Column(String(255), nullable=True, index=True)
    phone_e164 = Column(String(20), nullable=True, index=True)

    # Classification
    niche = Column(Enum(Niche), nullable=False)
    sub_niche = Column(Enum(SubNiche), nullable=True)
    maps_category = Column(String(100), nullable=True)
    size_estimate = Column(String(20), nullable=True)  # solo/micro/small

    # Location
    address = Column(Text, nullable=True)
    city = Column(String(100), nullable=False)
    province = Column(String(2), nullable=True)  # 2-letter
    region = Column(String(100), nullable=True)
    postal_code = Column(String(10), nullable=True)
    lat = Column(Float, nullable=True)
    lng = Column(Float, nullable=True)

    # Google Maps data
    maps_status = Column(Enum(MapsStatus), nullable=True)
    google_rating = Column(Float, nullable=True)
    google_review_count = Column(Integer, nullable=True)
    price_level = Column(Integer, nullable=True)
    opening_hours_json = Column(JSON, nullable=True)

    # Website info
    website_url = Column(String(500), nullable=True)
    website_type = Column(Enum(WebsiteType), nullable=True)
    website_status = Column(Enum(WebsiteStatus), nullable=True)

    # Social media
    facebook_url = Column(String(500), nullable=True)
    instagram_url = Column(String(500), nullable=True)
    linkedin_url = Column(String(500), nullable=True)
    other_social_json = Column(JSON, nullable=True)

    # Owner info
    owner_name = Column(String(255), nullable=True)
    owner_name_source = Column(String(50), nullable=True)
    owner_name_confidence = Column(Integer, nullable=True)  # 0-100

    # Meta flags
    is_chain = Column(Boolean, default=False)
    is_public_body = Column(Boolean, default=False)
    reject_reason = Column(String(100), nullable=True)

    # Soft delete flag
    is_deleted = Column(Boolean, default=False)

    # Lead scoring
    tier = Column(String(1), nullable=True)  # A/B/C
    fit_score = Column(Integer, nullable=True)  # 0-100
    pain_summary = Column(Text, nullable=True)  # English one-liner
    weakness_tags = Column(JSON, nullable=True)  # list of strings

    # Source tracking
    source = Column(String(50), nullable=True)  # google_maps/pagine_gialle/website
    source_query = Column(String(500), nullable=True)
    scrape_job_id = Column(String(36), ForeignKey("scrape_jobs.job_id"), nullable=True)
    scraped_at = Column(DateTime, nullable=True)

    # Status
    status = Column(Enum(CompanyStatus), default=CompanyStatus.NEW)
    status_changed_at = Column(DateTime, nullable=True)
    last_verified_at = Column(DateTime, nullable=True)
    next_refresh_at = Column(DateTime, nullable=True)

    # CRM notes
    crm_notes = Column(Text, nullable=True)

    # Relationships
    scrape_job = relationship("ScrapeJob", back_populates="companies", lazy="joined")
    contacts = relationship("Contact", back_populates="company", cascade="all, delete-orphan")
    website_audits = relationship("WebsiteAudit", back_populates="company", cascade="all, delete-orphan")
    lead_scores = relationship("LeadScore", back_populates="company", cascade="all, delete-orphan")
    mockups = relationship("Mockup", back_populates="company", cascade="all, delete-orphan")
    outbound_messages = relationship("OutboundMessage", back_populates="company", cascade="all, delete-orphan")
    inbound_messages = relationship("InboundMessage", back_populates="company", cascade="all, delete-orphan")
    deals = relationship("Deal", back_populates="company", cascade="all, delete-orphan")
    projects = relationship("Project", back_populates="company", cascade="all, delete-orphan")
    suppression_entries = relationship("SuppressionList", back_populates="company", cascade="all, delete-orphan")
    retainers = relationship("Retainer", back_populates="company", cascade="all, delete-orphan")

    __table_args__ = (
        Index("ix_companies_tier", "tier"),
        Index("ix_companies_fit_score", "fit_score"),
        Index("ix_companies_status", "status"),
    )