"""Cities seed table model for DaimoArc CRM."""
from datetime import datetime
from typing import Optional, List
from uuid import uuid4

from sqlalchemy import (
    Column,
    DateTime,
    String,
    Integer,
    Float,
)
from sqlalchemy.orm import relationship

from .base import Base, TimestampMixin


class City(Base, TimestampMixin):
    """Seed table of Italian cities for scraping."""

    __tablename__ = "cities"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))

    # Basic city info
    name = Column(String(100), nullable=False)
    province = Column(String(2), nullable=False)  # 2-letter provincial code
    region = Column(String(100), nullable=False)
    population = Column(Integer, nullable=True)

    # Geographic coordinates
    lat = Column(Float, nullable=True)
    lng = Column(Float, nullable=True)

    # Priority for scraping order
    priority_rank = Column(Integer, nullable=False)  # Milan=1, then by size

    __table_args__ = (
        {"sqlite_autoincrement": False},
    )