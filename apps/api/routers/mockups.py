"""Mockup API router for DaimoArc CRM."""
import json
import logging
import os
from datetime import datetime
from typing import Optional, List, Dict, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Form, Request
from fastapi.responses import HTMLResponse, FileResponse, JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, and_
from sqlalchemy.orm import selectinload
from pydantic import BaseModel, HttpUrl

from apps.api.database import get_db
from apps.api.models import (
    Company, Mockup, MockupVariant, MockupApproval, MockupVisit,
    CompanyStatus, User, NicheCategory
)
from apps.dashboard.auth import get_current_user, require_auth
from apps.mockups import MockupGenerator, generate_email_from_mockup, parse_email_template
from apps.llm.gateway import LLMGateway, ProviderConfig
from apps.api.settings_sync import get_base_url, get_mockup_base_url

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/mockups", tags=["mockups"])

# Pydantic schemas
class MockupGenerateRequest(BaseModel):
    company_id: str
    template_niche: Optional[str] = None
    variant_count: int = 1
    customizations: Dict[str, Any] = {}


class MockupUpdateRequest(BaseModel):
    niche_template: Optional[str] = None
    customizations: Dict[str, Any] = {}


class MockupApprovalRequest(BaseModel):
    status: str  # approved, rejected, changes_requested
    feedback: Optional[str] = None
    requested_changes: Optional[List[str]] = None


class EmailTemplateRequest(BaseModel):
    template_name: str  # introduction, follow_up, portfolio
    your_name: str
    mockup_url: Optional[str] = None


class MockupResponse(BaseModel):
    mockup_id: str
    company_id: str
    slug: str
    niche_template: str
    html_path: str
    status: str
    expires_at: datetime
    visit_count: int
    generated_at: datetime
    variants: List[Dict[str, Any]] = []
    approvals: List[Dict[str, Any]] = []


# Helper function to get mockup with relations
async def get_mockup_with_relations(db: AsyncSession, mockup_id: str) -> Optional[Mockup]:
    result = await db.execute(
        select(Mockup)
        .options(
            selectinload(Mockup.variants),
            selectinload(Mockup.approvals),
            selectinload(Mockup.company)
        )
        .where(Mockup.mockup_id == mockup_id)
    )
    return result.scalar_one_or_none()


@router.post("/generate", response_model=MockupResponse)
async def generate_mockup_endpoint(
    request: MockupGenerateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Generate mockup(s) for a company."""
    # Verify company exists
    company = await db.get(Company, request.company_id)
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")

    # Check if already has active mockup
    existing = await db.execute(
        select(Mockup).where(
            Mockup.company_id == request.company_id,
            Mockup.status == "active"
        )
    )
    existing_mockup = existing.scalar_one_or_none()

    generator = MockupGenerator()

    if existing_mockup:
        # Update existing mockup
        result = await generator.update_mockup(
            existing_mockup.mockup_id,
            request.customizations
        )
        mockup = await get_mockup_with_relations(db, existing_mockup.mockup_id)
    else:
        # Generate new mockup
        result = await generator.generate_for_lead(
            request.company_id,
            request.template_niche,
            request.variant_count,
            request.customizations
        )
        mockup = await get_mockup_with_relations(db, result.mockup_id)

    # Update company status to MOCKUP_READY
    company.status = CompanyStatus.MOCKUP_READY
    company.status_changed_at = datetime.utcnow()
    await db.commit()

    return _mockup_to_response(mockup)


def _mockup_to_response(mockup: Mockup) -> MockupResponse:
    """Convert Mockup model to response."""
    variants = [
        {
            "variant_id": v.variant_id,
            "name": v.name,
            "html_path": v.html_path,
            "changes": v.changes_json,
            "is_winner": v.is_winner,
            "visit_count": v.visit_count,
            "conversion_count": v.conversion_count,
        }
        for v in mockup.variants
    ]
    approvals = [
        {
            "approval_id": a.approval_id,
            "status": a.status,
            "requested_by": a.requested_by,
            "reviewed_by": a.reviewed_by,
            "reviewed_at": a.reviewed_at,
            "feedback": a.feedback,
            "requested_changes": a.requested_changes,
        }
        for a in mockup.approvals
    ]
    return MockupResponse(
        mockup_id=mockup.mockup_id,
        company_id=mockup.company_id,
        slug=mockup.slug,
        niche_template=mockup.niche_template,
        html_path=mockup.html_path,
        status=mockup.status,
        expires_at=mockup.expires_at,
        visit_count=mockup.visit_count,
        generated_at=mockup.generated_at,
        variants=variants,
        approvals=approvals,
    )


@router.get("/{mockup_id}", response_model=MockupResponse)
async def get_mockup(
    mockup_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Get mockup details."""
    mockup = await get_mockup_with_relations(db, mockup_id)
    if not mockup:
        raise HTTPException(status_code=404, detail="Mockup not found")
    return _mockup_to_response(mockup)


@router.get("/company/{company_id}", response_model=List[MockupResponse])
async def get_mockups_for_company(
    company_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """List all mockups for a company."""
    result = await db.execute(
        select(Mockup)
        .options(
            selectinload(Mockup.variants),
            selectinload(Mockup.approvals),
        )
        .where(Mockup.company_id == company_id)
        .order_by(Mockup.generated_at.desc())
    )
    mockups = result.scalars().all()
    return [_mockup_to_response(m) for m in mockups]


@router.get("/{mockup_id}/html")
async def serve_mockup_html(
    mockup_id: str,
    variant: Optional[str] = Query(None, description="Variant name (A, B, C, etc.)"),
    db: AsyncSession = Depends(get_db),
):
    """Serve mockup HTML (public, no auth required)."""
    # Get mockup or variant
    if variant:
        result = await db.execute(
            select(MockupVariant).where(
                MockupVariant.mockup_id == mockup_id,
                MockupVariant.name == variant.upper()
            )
        )
        mockup_variant = result.scalar_one_or_none()
        if not mockup_variant:
            raise HTTPException(status_code=404, detail="Variant not found")

        # Track visit
        visit = MockupVisit(
            mockup_id=mockup_id,
            variant_id=mockup_variant.variant_id,
            ip_hash="public",  # Would hash real IP in production
            ua_class="desktop"
        )
        db.add(visit)

        # Increment variant counter
        mockup_variant.visit_count += 1

        # Also increment main mockup
        mockup_result = await db.execute(select(Mockup).where(Mockup.mockup_id == mockup_id))
        mockup = mockup_result.scalar_one_or_none()
        if mockup:
            mockup.visit_count += 1
            mockup.last_visit_at = datetime.utcnow()
            if not mockup.first_visit_at:
                mockup.first_visit_at = datetime.utcnow()

        await db.commit()

        # Serve file
        generator = MockupGenerator()
        file_path = generator.storage_path / mockup_variant.html_path
        if file_path.exists():
            return FileResponse(file_path, media_type="text/html")

    else:
        # Main mockup
        mockup = await db.get(Mockup, mockup_id)
        if not mockup:
            raise HTTPException(status_code=404, detail="Mockup not found")

        # Track visit
        visit = MockupVisit(
            mockup_id=mockup_id,
            ip_hash="public",
            ua_class="desktop"
        )
        db.add(visit)
        mockup.visit_count += 1
        mockup.last_visit_at = datetime.utcnow()
        if not mockup.first_visit_at:
            mockup.first_visit_at = datetime.utcnow()
        await db.commit()

        generator = MockupGenerator()
        file_path = generator.storage_path / mockup.html_path
        if file_path.exists():
            return FileResponse(file_path, media_type="text/html")

    raise HTTPException(status_code=404, detail="Mockup file not found")


@router.get("/{mockup_id}/preview", response_class=HTMLResponse)
async def preview_mockup(
    mockup_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Preview mockup with edit controls."""
    mockup = await get_mockup_with_relations(db, mockup_id)
    if not mockup:
        raise HTTPException(status_code=404, detail="Mockup not found")

    company = await db.get(Company, mockup.company_id)

    generator = MockupGenerator()
    template_config = generator.get_template_config(mockup.niche_template)

    # Generate preview HTML with edit mode
    preview_html = await generator._render_mockup(
        company,
        template_config,
        customizations={},
        edit_mode=True,
        edit_url=f"/mockups/{mockup_id}/edit",
        preview_url=f"/mockups/{mockup_id}/html",
        slug=mockup.slug
    )

    return HTMLResponse(preview_html)


@router.post("/{mockup_id}/update", response_model=MockupResponse)
async def update_mockup(
    mockup_id: str,
    request: MockupUpdateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Update mockup content/template."""
    mockup = await db.get(Mockup, mockup_id)
    if not mockup:
        raise HTTPException(status_code=404, detail="Mockup not found")

    generator = MockupGenerator()
    result = await generator.update_mockup(mockup_id, request.customizations)

    updated_mockup = await get_mockup_with_relations(db, mockup_id)
    return _mockup_to_response(updated_mockup)


@router.post("/{mockup_id}/variants", response_model=MockupResponse)
async def create_variants(
    mockup_id: str,
    variant_count: int = Form(2, ge=1, le=4),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Create A/B test variants for a mockup."""
    mockup = await db.get(Mockup, mockup_id)
    if not mockup:
        raise HTTPException(status_code=404, detail="Mockup not found")

    # Check existing variants
    existing_count = await db.scalar(
        select(func.count(MockupVariant.variant_id)).where(MockupVariant.mockup_id == mockup_id)
    )
    if existing_count + variant_count > 4:
        raise HTTPException(status_code=400, detail="Maximum 4 variants allowed (A + 3)")

    company = await db.get(Company, mockup.company_id)
    generator = MockupGenerator()
    template_config = generator.get_template_config(mockup.niche_template)

    # Generate new variants
    mockup_dir = generator.storage_path / mockup.slug
    variants = generator._generate_variants(
        company, template_config, mockup_id, variant_count, mockup_dir
    )

    for variant in variants:
        db.add(variant)

    await db.commit()

    updated_mockup = await get_mockup_with_relations(db, mockup_id)
    return _mockup_to_response(updated_mockup)


@router.post("/{mockup_id}/approve", response_model=MockupResponse)
async def approve_mockup(
    mockup_id: str,
    request: MockupApprovalRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Approve/reject/request changes for a mockup."""
    mockup = await get_mockup_with_relations(db, mockup_id)
    if not mockup:
        raise HTTPException(status_code=404, detail="Mockup not found")

    # Create approval record
    approval = MockupApproval(
        mockup_id=mockup_id,
        status=request.status,
        requested_by=current_user.user_id,
        reviewed_by=current_user.user_id,
        reviewed_at=datetime.utcnow(),
        feedback=request.feedback,
        requested_changes=request.requested_changes or [],
    )
    db.add(approval)

    # Update mockup status based on approval
    if request.status == "approved":
        mockup.status = "approved"
        # Update company status
        company = await db.get(Company, mockup.company_id)
        if company:
            company.status = CompanyStatus.MOCKUP_APPROVED
            company.status_changed_at = datetime.utcnow()
    elif request.status == "rejected":
        mockup.status = "rejected"
    elif request.status == "changes_requested":
        mockup.status = "changes_requested"

    await db.commit()

    updated_mockup = await get_mockup_with_relations(db, mockup_id)
    return _mockup_to_response(updated_mockup)


@router.post("/{mockup_id}/email-preview", response_class=HTMLResponse)
async def email_preview(
    mockup_id: str,
    request: EmailTemplateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Preview email template with mockup link."""
    mockup = await db.get(Mockup, mockup_id)
    if not mockup:
        raise HTTPException(status_code=404, detail="Mockup not found")

    company = await db.get(Company, mockup.company_id)
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")

    # Build public mockup URL from settings
    mockup_base_url = await get_mockup_base_url()
    mockup_public_url = f"{mockup_base_url}/p/{mockup.slug}"

    # Generate email
    email_content = generate_email_from_mockup(
        template_name=request.template_name,
        business_name=company.business_name,
        city=company.city,
        owner_name=company.owner_name,
        your_name=request.your_name,
        mockup_public_url=mockup_public_url,
    )

    parsed = parse_email_template(email_content)
    html_email = generate_email_html(parsed["subject"], parsed["body"], mockup_public_url)

    return HTMLResponse(html_email)


@router.post("/generate-with-llm", response_model=MockupResponse)
async def generate_mockup_with_llm(
    company_id: str = Form(...),
    template_niche: Optional[str] = Form(None),
    customizations: Optional[str] = Form(None),  # JSON string of customizations
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Generate mockup with LLM-generated Italian copy."""
    import os
    import json
    from apps.llm.gateway import generate_mockup_copy

    # Verify company exists
    company = await db.get(Company, company_id)
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")

    # Parse customizations if provided
    custom_dict = {}
    if customizations:
        try:
            custom_dict = json.loads(customizations)
        except json.JSONDecodeError:
            raise HTTPException(status_code=400, detail="Invalid customizations JSON")

    # Build prompt data
    prompt_data = {
        "business_name": company.business_name or "Azienda",
        "city": company.city or "Città",
        "phone": company.phone_e164 or "",
        "address": company.address or "",
        "province": company.province or "",
        "review_count": 0,
        "google_rating": 4.5,
        "niche": template_niche or "trades"
    }

    # Generate LLM copy
    llm_copy = None
    try:
        llm_copy = await generate_mockup_copy(**prompt_data)
        logger.info(f"Generated LLM copy for company {company_id}")
    except Exception as e:
        logger.warning(f"LLM generation failed, using fallback: {e}")
        # Continue with default template content

    # Generate mockup with LLM content
    generator = MockupGenerator()
    if llm_copy:
        custom_dict["llm_copy"] = llm_copy

    result = await generator.generate_for_lead(
        company_id,
        template_niche,
        variant_count=1,
        customizations=custom_dict
    )
    mockup = await get_mockup_with_relations(db, result.mockup_id)

    # Update company status
    company.status = CompanyStatus.MOCKUP_READY
    company.status_changed_at = datetime.utcnow()
    await db.commit()

    return _mockup_to_response(mockup)


@router.get("/templates/list")
async def list_templates(
    current_user: User = Depends(require_auth),
):
    """List available mockup templates."""
    generator = MockupGenerator()
    return generator.list_templates()