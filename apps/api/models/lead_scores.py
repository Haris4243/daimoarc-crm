"""Lead scoring history model for DaimoArc CRM."""
from datetime import datetime
from typing import Dict, Any
from uuid import uuid4

from sqlalchemy import (
    Column,
    DateTime,
    String,
    Integer,
    JSON,
    ForeignKey,
)
from sqlalchemy.orm import relationship

from .base import Base, TimestampMixin



class LeadScore(Base, TimestampMixin):
    """Historical record of lead scoring."""

    __tablename__ = "lead_scores"

    score_id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    company_id = Column(String(36), ForeignKey("companies.company_id"), nullable=False)

    scored_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    fit_score = Column(Integer, nullable=False)  # 0-100
    components_json = Column(JSON, nullable=False)  # Breakdown for dashboard
    version = Column(String(20), nullable=False)  # Scoring rules version

    # Relationships
    company = relationship("Company", back_populates="lead_scores")