"""Scrape jobs and queue models for DaimoArc CRM."""
from datetime import datetime
from typing import Optional, List
from uuid import uuid4

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    String,
    Text,
    JSON,
)
from sqlalchemy.orm import relationship, foreign

from .base import Base, TimestampMixin
from .enums import NicheCategory, ScrapeJobStatus


class ScrapeJob(Base, TimestampMixin):
    """Individual scrape job for a city/niche combination."""

    __tablename__ = "scrape_jobs"

    job_id = Column("job_id", String(36), primary_key=True, default=lambda: str(uuid4()))
    city_id = Column("city_id", String(36), ForeignKey("cities.id"), nullable=False)
    niche = Column(Enum(NicheCategory), nullable=False)
    query_text = Column(Text, nullable=False)

    # Status - stored as string but exposed as enum
    _status = Column("status", String(20), nullable=False)
    attempts = Column(Integer, default=0, nullable=False)

    # Timing
    started_at = Column(DateTime, nullable=True)
    finished_at = Column(DateTime, nullable=True)

    # Results
    results_count = Column(Integer, nullable=False, default=0)
    new_leads_count = Column(Integer, nullable=False, default=0)

    # Errors
    error = Column(Text, nullable=True)

    # Soft delete flag
    is_deleted = Column(Boolean, default=False)

    # Relationships
    city = relationship("City", lazy="joined", foreign_keys=[city_id])
    companies = relationship("Company", back_populates="scrape_job")

    @property
    def id(self) -> str:
        """Primary key accessor (alias for job_id)."""
        return self.job_id

    @property
    def status(self) -> ScrapeJobStatus:
        """Status as enum."""
        return ScrapeJobStatus(self._status) if self._status else None

    @status.setter
    def status(self, value: ScrapeJobStatus | str):
        self._status = value.value if isinstance(value, ScrapeJobStatus) else value


class ScrapeQueue(Base, TimestampMixin):
    """Queue for pending scrape jobs."""

    __tablename__ = "scrape_queue"

    queue_id = Column("queue_id", String(36), primary_key=True, default=lambda: str(uuid4()))

    # Job reference
    job_id = Column("job_id", String(36), nullable=True)

    # City info (denormalized for fast querying)
    city_id = Column(String(36), nullable=True)
    city_name = Column(String(100), nullable=False)
    province = Column(String(2), nullable=True)
    region = Column(String(100), nullable=True)

    # Niche being scraped
    niche = Column(Enum(NicheCategory), nullable=False)
    query_text = Column(String(200), nullable=False)

    # Priority
    priority_rank = Column(Integer, nullable=True)

    # Status
    status = Column(String(50), default="pending", nullable=False)
    scheduled_at = Column(DateTime, nullable=True)
    started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)

    # Results tracking
    results_count = Column(Integer, nullable=True)
    new_leads_count = Column(Integer, nullable=True)

    # Errors
    error = Column(Text, nullable=True)