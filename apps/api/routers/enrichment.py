"""Enrichment API endpoints."""
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from pydantic import BaseModel, Field

from apps.api.models import Company
from apps.api.database import async_session_maker
from apps.enrichment import EnrichCompanyService, WebsiteAnalyzer

router = APIRouter(prefix="/enrichment", tags=["enrichment"])


class EnrichmentResult(BaseModel):
    """Result of enrichment operation."""
    company_id: str
    success: bool
    updated_fields: List[str] = Field(default_factory=list)
    website_url: Optional[str] = None
    email: Optional[str] = None
    social_urls: dict = Field(default_factory=dict)
    owner_name: Optional[str] = None
    confidence: int = 0
    audit_score: Optional[int] = None
    error: Optional[str] = None

    class Config:
        from_attributes = True


class WebsiteAnalysisResult(BaseModel):
    """Result of website analysis."""
    url: str
    status_code: int = 0
    is_reachable: bool = False
    quality_score: int = 0
    has_contact_page: bool = False
    has_ssl: bool = False
    page_size_kb: float = 0.0
    title: Optional[str] = None
    description: Optional[str] = None
    h1_count: int = 0
    contact_methods: List[str] = Field(default_factory=list)
    social_links: dict = Field(default_factory=dict)
    email: Optional[str] = None
    owner_name: Optional[str] = None
    error: Optional[str] = None


@router.post("/companies/{company_id}", response_model=EnrichmentResult)
async def enrich_company_endpoint(company_id: str, background_tasks: BackgroundTasks):
    """Enrich a single company by analyzing their website."""
    service = EnrichCompanyService()
    try:
        result = await service.enrich_company(company_id)
        return EnrichmentResult(**result.__dict__)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))
    finally:
        await service.close()


@router.get("/analyze/{url:path}", response_model=WebsiteAnalysisResult)
async def analyze_website_endpoint(url: str):
    """Analyze a website for quality metrics and contact info."""
    analyzer = WebsiteAnalyzer()
    try:
        analysis = await analyzer.analyze(url)
        return WebsiteAnalysisResult(**analysis.__dict__)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))
    finally:
        await analyzer.close()