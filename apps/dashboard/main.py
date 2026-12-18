from fastapi import APIRouter, Request, Depends, Query, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, or_, and_
from sqlalchemy.orm import selectinload
from typing import Optional
import math
from datetime import datetime
from uuid import uuid4
import csv
import io

from apps.api.database import get_db
from apps.api.models import (
    LeadTier, NicheCategory, Niche, City, WebsiteType, Contact,
    Company, ScrapeJob, ScrapeJobStatus, CompanyStatus, User,
    Mockup, MockupVariant, MockupApproval
)
from apps.api.models.enums import EmailType, EmailSource, ContactRole
from apps.dashboard.auth import get_current_user, require_auth, get_user_context
from apps.enrichment import EnrichCompanyService, WebsiteAnalyzer
from apps.mockups import MockupGenerator
from apps.dashboard.approval_queue import router as approval_router
from apps.dashboard.deals import router as deals_router

router = APIRouter()
router.include_router(approval_router)
router.include_router(deals_router)

# Import projects router after templates is defined to avoid circular import
from apps.dashboard.projects import router as projects_router
router.include_router(projects_router)

# Import payments router
from apps.dashboard.payments import router as payments_router
router.include_router(payments_router)

# Import retainers router
from apps.dashboard.retainers import router as retainers_router
router.include_router(retainers_router)

# Import tasks router
from apps.dashboard.tasks import router as tasks_router
router.include_router(tasks_router)

# Import overview router
from apps.dashboard.overview import router as overview_router
router.include_router(overview_router)

# Import health router
from apps.dashboard.health import router as health_router
router.include_router(health_router)

# Import settings router
from apps.dashboard.settings import router as settings_router
router.include_router(settings_router)

# Import export router
from apps.dashboard.export import router as export_router
router.include_router(export_router)

# Import campaigns router
from apps.dashboard.campaigns import router as campaigns_router
router.include_router(campaigns_router)

# Import CRM router (placeholder)
from apps.dashboard.crm import router as crm_router
router.include_router(crm_router)

templates = Jinja2Templates(directory="apps/dashboard/templates")

# Import inbox router after templates is defined to avoid circular import
from apps.dashboard.inbox import router as inbox_router
router.include_router(inbox_router)

# Add custom filters to Jinja2
templates.env.filters['slugify'] = lambda x: x.lower().replace(' ', '-').replace('_', '-').replace("'", "").replace(".", "") if x else ''


def city_slug(city_name: str) -> str:
    """Generate slug from city name string."""
    return city_name.lower().replace(' ', '-').replace("'", "").replace(".", "")


@router.get("/", response_class=HTMLResponse)
async def dashboard_home(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    # Get stats for header
    total_leads = await db.scalar(select(func.count(Company.company_id)))
    tier_a = await db.scalar(select(func.count(Company.company_id)).where(Company.tier == "A"))
    tier_b = await db.scalar(select(func.count(Company.company_id)).where(Company.tier == "B"))

    stats = {
        "total_leads": total_leads or 0,
        "tier_a": tier_a or 0,
        "tier_b": tier_b or 0,
    }

    return templates.TemplateResponse(request, "dashboard.html", {
        "request": request,
        "stats": stats,
        "user": get_user_context(current_user)})


@router.get("/leads", response_class=HTMLResponse)
async def leads_index(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    # Get stats for header
    total_leads = await db.scalar(select(func.count(Company.company_id)).where(Company.is_deleted == False))
    tier_a = await db.scalar(select(func.count(Company.company_id)).where(and_(Company.tier == LeadTier.TIER_A, Company.is_deleted == False)))
    tier_b = await db.scalar(select(func.count(Company.company_id)).where(and_(Company.tier == LeadTier.TIER_B, Company.is_deleted == False)))

    stats = {
        "total_leads": total_leads or 0,
        "tier_a": tier_a or 0,
        "tier_b": tier_b or 0,
    }

    # Get filter options - niches from enum
    niches = [
        {"value": n.value, "label": n.value.replace('_', ' ').title()}
        for n in NicheCategory
    ]

    cities_result = await db.execute(select(City).order_by(City.priority_rank))
    cities = cities_result.scalars().all()

    statuses = [
        {"value": s.value, "label": s.value.replace('_', ' ').title()} for s in CompanyStatus
    ]

    return templates.TemplateResponse(request, "leads/index.html", {
        "stats": stats,
        "user": get_user_context(current_user),
        "niches": niches,
        "cities": cities,
        "statuses": statuses,
        "total": stats["total_leads"]})


@router.get("/leads/export")
async def leads_export(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Export current leads as CSV."""
    result = await db.execute(
        select(Company)
        .where(Company.is_deleted == False)
        .order_by(Company.created_at.desc())
    )
    companies = result.scalars().all()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Company ID", "Business Name", "Niche", "Tier", "Status", "City", "Address", "Phone", "Website", "Source"])
    for company in companies:
        niche = company.niche.value if hasattr(company.niche, "value") else company.niche
        status = company.status.value if hasattr(company.status, "value") else company.status
        writer.writerow([
            company.company_id,
            company.business_name,
            niche or "",
            company.tier or "",
            status or "",
            company.city or "",
            company.address or "",
            company.phone_e164 or "",
            company.website_url or "",
            company.source or "",
        ])
    output.seek(0)
    return StreamingResponse(
        io.BytesIO(output.getvalue().encode("utf-8")),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=leads_export.csv"},
    )


@router.get("/leads/table", response_class=HTMLResponse)
async def leads_table(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
    page: Optional[str] = Query(None),
    per_page: Optional[str] = Query(None),
    q: Optional[str] = Query(None),
    niche: Optional[str] = Query(None),
    tier: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    city: Optional[str] = Query(None),
):
    try:
        page_number = int(page) if page else 1
        per_page_number = int(per_page) if per_page else 50
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Page and per_page must be integers")
    if page_number < 1 or per_page_number < 1 or per_page_number > 200:
        raise HTTPException(status_code=400, detail="Invalid pagination values")

    page = page_number
    per_page = per_page_number

    # Build query - no selectinload for enum/string columns
    query = select(Company).options(selectinload(Company.contacts)).where(Company.is_deleted == False)

    # Apply filters
    if q:
        search_term = f"%{q}%"
        query = query.where(
            or_(
                Company.business_name.ilike(search_term),
                Company.phone_e164.ilike(search_term),
                Company.website_url.ilike(search_term),
                Company.address.ilike(search_term),
            )
        )

    if niche:
        query = query.where(Company.niche == NicheCategory(niche))

    if tier:
        query = query.where(Company.tier == LeadTier(tier))

    if status:
        query = query.where(Company.status == CompanyStatus(status))

    if city:
        query = query.where(Company.city == city)

    # Get total count
    count_query = select(func.count()).select_from(query.subquery())
    total = await db.scalar(count_query) or 0

    # Pagination
    total_pages = math.ceil(total / per_page) if total > 0 else 1
    page = min(page, total_pages)
    offset = (page - 1) * per_page

    # Order by created_at desc
    query = query.order_by(Company.created_at.desc()).offset(offset).limit(per_page)

    result = await db.execute(query)
    leads = result.scalars().all()

    next_page = page + 1 if page < total_pages else None
    has_more = page < total_pages

    return templates.TemplateResponse(request, "leads/_table.html", {
        "leads": leads,
        "total": total,
        "page": page,
        "total_pages": total_pages,
        "next_page": next_page,
        "has_more": has_more,
        "per_page": per_page})


@router.get("/leads/new", response_class=HTMLResponse)
async def new_lead_form(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Render the add-lead form."""
    return templates.TemplateResponse(
        request,
        "leads/_new_modal.html",
        {"request": request, "niches": list(Niche), "statuses": list(CompanyStatus), "tiers": ["A", "B", "C"]},
    )


@router.get("/leads/{lead_id}", response_class=HTMLResponse)
async def lead_detail(
    lead_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Render lead details in the Leads modal."""
    result = await db.execute(
        select(Company)
        .options(
            selectinload(Company.contacts),
            selectinload(Company.website_audits),
            selectinload(Company.lead_scores),
        )
        .where(Company.company_id == lead_id, Company.is_deleted == False)
    )
    lead = result.scalars().unique().first()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    return templates.TemplateResponse(
        request,
        "leads/_detail_modal.html",
        {
            "request": request,
            "lead": lead,
            "user": get_user_context(current_user),
        },
    )


@router.post("/leads/new", response_class=HTMLResponse)
async def create_lead(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
    business_name: str = Form(...),
    niche: str = Form(...),
    city: str = Form(...),
    address: Optional[str] = Form(None),
    phone_e164: Optional[str] = Form(None),
    email: Optional[str] = Form(None),
    contact_name: Optional[str] = Form(None),
    website_url: Optional[str] = Form(None),
    tier: Optional[str] = Form(None),
    status: str = Form(CompanyStatus.NEW.value),
    crm_notes: Optional[str] = Form(None),
):
    """Create a manually-added lead."""
    try:
        niche_enum = Niche(niche)
        status_enum = CompanyStatus(status)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid niche or status") from exc

    lead = Company(
        company_id=str(uuid4()),
        business_name=business_name.strip(),
        niche=niche_enum,
        city=city.strip(),
        address=address or None,
        phone_e164=phone_e164 or None,
        website_url=website_url or None,
        tier=tier or None,
        status=status_enum,
        crm_notes=crm_notes or None,
        source="manual",
        is_deleted=False,
    )
    db.add(lead)
    await db.flush()

    if email and email.strip():
        name_parts = (contact_name or "").strip().split(maxsplit=1)
        contact = Contact(
            contact_id=str(uuid4()),
            company_id=lead.company_id,
            first_name=name_parts[0] if name_parts else None,
            last_name=name_parts[1] if len(name_parts) > 1 else None,
            role=ContactRole.GENERIC,
            is_primary=True,
            email=email.strip().lower(),
            email_type=EmailType.GENERIC,
            email_source=EmailSource.OTHER,
            email_source_url=website_url or None,
            email_confidence=60,
            phone_e164=phone_e164 or None,
        )
        db.add(contact)
        await db.flush()
        if not contact.contact_id:
            raise RuntimeError("Failed to create lead contact")
    await db.commit()
    return HTMLResponse(
        '<div class="p-4 text-green-700">Lead created successfully.</div>'
    )


@router.get("/leads/{lead_id}/edit", response_class=HTMLResponse)
async def lead_edit_form(
    lead_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    result = await db.execute(
        select(Company).where(Company.company_id == lead_id, Company.is_deleted == False)
    )
    lead = result.scalar_one_or_none()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    return templates.TemplateResponse(
        request,
        "leads/_edit_modal.html",
        {
            "request": request,
            "lead": lead,
            "statuses": list(CompanyStatus),
            "tiers": ["A", "B", "C"],
        },
    )


@router.post("/leads/{lead_id}/edit", response_class=HTMLResponse)
async def update_lead(
    lead_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
    tier: Optional[str] = Form(None),
    status: str = Form(...),
    crm_notes: Optional[str] = Form(None),
):
    result = await db.execute(
        select(Company).where(Company.company_id == lead_id, Company.is_deleted == False)
    )
    lead = result.scalar_one_or_none()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    try:
        lead.status = CompanyStatus(status)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid status")
    lead.tier = tier or None
    lead.crm_notes = crm_notes
    await db.commit()
    return HTMLResponse('<div class="p-4 text-green-700">Lead updated.</div>')


@router.get("/scraping", response_class=HTMLResponse)
async def scraping_matrix(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
    action_result: str = None,
):
    # Check if this is an HTMX request (has HX-Target header)
    is_htmx = request.headers.get("HX-Target") is not None

    # Get all active niches and cities - use only valid enum values
    valid_niche_values = [n.value for n in NicheCategory]
    niches = [NicheCategory(n) for n in valid_niche_values]

    cities_result = await db.execute(select(City).order_by(City.priority_rank))
    cities = cities_result.scalars().all()

    # Get scraping jobs with their results, filtering for valid niches only
    jobs_result = await db.execute(
        select(ScrapeJob).where(
            ScrapeJob.is_deleted == False,
            ScrapeJob.niche.in_(valid_niche_values)
        )
    )
    jobs = jobs_result.scalars().all()

    # Build matrix
    matrix = {}
    city_totals = {}
    niche_totals = {niche.value: 0 for niche in niches}
    grand_total = 0

    for job in jobs:
        city_name = job.city.name if job.city else None
        city_slug_key = city_slug(city_name) if city_name else str(job.city_id) if job.city_id else "unknown"
        key = f"{city_slug_key}|{job.niche.value}"
        status_val = job._status if job._status else "pending"
        status_label = status_val.replace('_', ' ').title()

        matrix[key] = {
            "job_id": str(job.id),
            "status": status_val,
            "status_label": status_label,
            "leads_count": job.results_count or 0,
            "tier_a": 0,  # Not tracked in model yet
            "tier_b": 0,
            "tier_c": 0,
            "started_at": job.started_at.strftime("%d/%m/%Y %H:%M") if job.started_at else None,
            "completed_at": job.finished_at.strftime("%d/%m/%Y %H:%M") if job.finished_at else None,
            "error": job.error,
        }

        city_totals[city_slug_key] = city_totals.get(city_slug_key, 0) + (job.results_count or 0)
        niche_totals[job.niche.value] = niche_totals.get(job.niche.value, 0) + (job.results_count or 0)
        grand_total += job.results_count or 0

    # Stats
    stats = {
        "total_jobs": len(jobs),
        "running": sum(1 for j in jobs if j._status == ScrapeJobStatus.RUNNING.value),
        "completed_today": sum(1 for j in jobs if j._status == ScrapeJobStatus.DONE.value and j.finished_at and j.finished_at.date() == datetime.utcnow().date()),
        "leads_found": grand_total,
    }

    # Prepare niches with label for template
    niches_with_labels = [
        {"value": n.value, "label": n.value.replace('_', ' ').title()}
        for n in niches
    ]

    # Add slug to cities for template
    cities_with_slug = []
    for city in cities:
        cities_with_slug.append({
            "name": city.name,
            "province": city.province,
            "region": city.region,
            "slug": city_slug(city.name),
        })

    template_name = "scraping/_matrix.html" if is_htmx else "scraping/index.html"

    return templates.TemplateResponse(request, template_name, {
        "niches": niches_with_labels,
        "cities": cities_with_slug,
        "matrix": matrix,
        "city_totals": city_totals,
        "niche_totals": niche_totals,
        "grand_total": grand_total,
        "stats": stats,
        "user": get_user_context(current_user),
        "action_result": action_result})


# ============================================================
# Lead Action Endpoints
# ============================================================

@router.post("/leads/bulk/approve-mockup", response_class=HTMLResponse)
async def bulk_approve_mockup_static(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
    lead_ids: str = Form(""),
):
    ids = [lid.strip() for lid in lead_ids.split(",") if lid.strip()]
    if ids:
        result = await db.execute(select(Company).where(Company.company_id.in_(ids), Company.is_deleted == False))
        for lead in result.scalars().all():
            lead.status = CompanyStatus.MOCKUP_APPROVED
        await db.commit()
    return await leads_table(request, db, current_user, page=1, per_page=50, q=None, niche=None, tier=None, status=None, city=None)


@router.post("/leads/bulk/queue-email", response_class=HTMLResponse)
async def bulk_queue_email_static(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
    lead_ids: str = Form(""),
):
    ids = [lid.strip() for lid in lead_ids.split(",") if lid.strip()]
    if ids:
        result = await db.execute(select(Company).where(Company.company_id.in_(ids), Company.is_deleted == False))
        for lead in result.scalars().all():
            lead.status = CompanyStatus.QUEUED
        await db.commit()
    return await leads_table(request, db, current_user, page=1, per_page=50, q=None, niche=None, tier=None, status=None, city=None)


@router.post("/leads/bulk/park", response_class=HTMLResponse)
async def bulk_park_static(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
    lead_ids: str = Form(""),
):
    ids = [lid.strip() for lid in lead_ids.split(",") if lid.strip()]
    if ids:
        result = await db.execute(select(Company).where(Company.company_id.in_(ids), Company.is_deleted == False))
        for lead in result.scalars().all():
            lead.status = CompanyStatus.PARKED
        await db.commit()
    return await leads_table(request, db, current_user, page=1, per_page=50, q=None, niche=None, tier=None, status=None, city=None)


@router.post("/leads/bulk/reject", response_class=HTMLResponse)
async def bulk_reject_static(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
    lead_ids: str = Form(""),
):
    ids = [lid.strip() for lid in lead_ids.split(",") if lid.strip()]
    if ids:
        result = await db.execute(select(Company).where(Company.company_id.in_(ids), Company.is_deleted == False))
        for lead in result.scalars().all():
            lead.is_deleted = True
            lead.status = CompanyStatus.REJECTED
        await db.commit()
    return await leads_table(request, db, current_user, page=1, per_page=50, q=None, niche=None, tier=None, status=None, city=None)


@router.post("/leads/{lead_id}/approve-mockup", response_class=HTMLResponse)
async def approve_mockup(
    lead_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Approve mockup and queue email for a lead."""
    result = await db.execute(select(Company).where(Company.company_id == lead_id, Company.is_deleted == False))
    lead = result.scalar_one_or_none()

    if not lead:
        return HTMLResponse("Lead not found", status_code=404)

    # Update status to mockup_approved
    lead.status = CompanyStatus.MOCKUP_APPROVED
    await db.commit()

    return await leads_table(request, db, current_user, page=1, per_page=50, q=None, niche=None, tier=None, status=None, city=None)


@router.post("/leads/{lead_id}/queue-email", response_class=HTMLResponse)
async def queue_email(
    lead_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Queue email for sending."""
    result = await db.execute(select(Company).where(Company.company_id == lead_id, Company.is_deleted == False))
    lead = result.scalar_one_or_none()

    if not lead:
        return HTMLResponse("Lead not found", status_code=404)

    # Update status to queued
    lead.status = CompanyStatus.QUEUED
    await db.commit()

    return await leads_table(request, db, current_user, page=1, per_page=50, q=None, niche=None, tier=None, status=None, city=None)


@router.post("/leads/{lead_id}/reject", response_class=HTMLResponse)
async def reject_lead(
    lead_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Reject a lead (soft delete)."""
    result = await db.execute(select(Company).where(Company.company_id == lead_id, Company.is_deleted == False))
    lead = result.scalar_one_or_none()

    if not lead:
        return HTMLResponse("Lead not found", status_code=404)

    # Soft delete
    lead.is_deleted = True
    lead.status = CompanyStatus.REJECTED
    await db.commit()
    return await leads_table(request, db, current_user, page=1, per_page=50, q=None, niche=None, tier=None, status=None, city=None)


@router.post("/leads/{lead_id}/park", response_class=HTMLResponse)
async def park_lead(
    lead_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Park a lead (temporarily hide)."""
    result = await db.execute(select(Company).where(Company.company_id == lead_id, Company.is_deleted == False))
    lead = result.scalar_one_or_none()

    if not lead:
        return HTMLResponse("Lead not found", status_code=404)

    lead.status = CompanyStatus.PARKED
    await db.commit()

    return await leads_table(request, db, current_user, page=1, per_page=50, q=None, niche=None, tier=None, status=None, city=None)


@router.post("/leads/{lead_id}/unpark", response_class=HTMLResponse)
async def unpark_lead(
    lead_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Unpark a lead (restore to previous state)."""
    result = await db.execute(select(Company).where(Company.company_id == lead_id, Company.is_deleted == False))
    lead = result.scalar_one_or_none()

    if not lead:
        return HTMLResponse("Lead not found", status_code=404)

    # Restore to enriched status
    lead.status = CompanyStatus.ENRICHED
    await db.commit()

    return await leads_table(request, db, current_user, page=1, per_page=50, q=None, niche=None, tier=None, status=None, city=None)


@router.post("/leads/{lead_id}/delete", response_class=HTMLResponse)
async def delete_lead(
    lead_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Permanently delete a lead."""
    result = await db.execute(select(Company).where(Company.company_id == lead_id))
    lead = result.scalar_one_or_none()

    if not lead:
        return HTMLResponse("Lead not found", status_code=404)

    # Hard delete
    await db.delete(lead)
    await db.commit()
    return await leads_table(request, db, current_user, page=1, per_page=50, q=None, niche=None, tier=None, status=None, city=None)

# ============================================================
# Scraping Job Action Endpoints
# ============================================================

@router.post("/scraping/job/{job_id}/start", response_class=HTMLResponse)
async def start_scraping_job(
    job_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Start a scraping job."""
    result = await db.execute(select(ScrapeJob).where(ScrapeJob.job_id == job_id, ScrapeJob.is_deleted == False))
    job = result.scalar_one_or_none()

    if not job:
        return HTMLResponse("Job not found", status_code=404)

    # Update status to running
    job.status = ScrapeJobStatus.RUNNING
    job.started_at = datetime.utcnow()
    await db.commit()

    # Return updated matrix
    return await scraping_matrix(request, db, current_user=current_user)


@router.post("/scraping/job/{job_id}/cancel", response_class=HTMLResponse)
async def cancel_scraping_job(
    job_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Cancel a scraping job."""
    result = await db.execute(select(ScrapeJob).where(ScrapeJob.job_id == job_id, ScrapeJob.is_deleted == False))
    job = result.scalar_one_or_none()

    if not job:
        return HTMLResponse("Job not found", status_code=404)

    # Update status to failed/cancelled
    job.status = ScrapeJobStatus.FAILED
    job.error = "Cancelled by user"
    job.finished_at = datetime.utcnow()
    await db.commit()

    return await scraping_matrix(request, db, current_user=current_user)


@router.get("/scraping/refresh", response_class=HTMLResponse)
async def refresh_scraping(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Refresh scraping matrix."""
    return await scraping_matrix(request, db, current_user=current_user)


@router.post("/scraping/start-all", response_class=HTMLResponse)
async def start_all_pending(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Start all pending scraping jobs."""
    is_htmx = request.headers.get("HX-Target") is not None

    # Get valid niche values to filter
    valid_niche_values = [n.value for n in NicheCategory]

    result = await db.execute(
        select(ScrapeJob).where(
            ScrapeJob._status == ScrapeJobStatus.PENDING.value,
            ScrapeJob.is_deleted == False,
            ScrapeJob.niche.in_(valid_niche_values)
        )
    )
    jobs = result.scalars().all()

    for job in jobs:
        job._status = ScrapeJobStatus.RUNNING.value
        job.started_at = datetime.utcnow()

    if jobs:
        await db.commit()

    return await scraping_matrix(request, db, current_user=current_user, action_result="Started {} pending jobs".format(len(jobs)) if is_htmx else None)


# ============================================================
# Enrichment Endpoints
# ============================================================

@router.post("/leads/{lead_id}/enrich", response_class=HTMLResponse)
async def enrich_lead(
    lead_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Enrich a lead by analyzing their website."""
    result = await db.execute(select(Company).where(Company.company_id == lead_id, Company.is_deleted == False))
    lead = result.scalar_one_or_none()

    if not lead:
        return HTMLResponse("Lead not found", status_code=404)

    if not lead.website_url:
        return HTMLResponse("Lead has no website URL", status_code=400)

    service = EnrichCompanyService()
    try:
        enrichment_result = await service.enrich_company(str(lead_id))
        await db.refresh(lead)
        return templates.TemplateResponse(request, "leads/_row.html", {"lead": lead, "enrichment_result": enrichment_result})
    finally:
        await service.close()


@router.get("/enrichment/status", response_class=HTMLResponse)
async def enrichment_status(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Show enrichment status overview."""
    total = await db.scalar(select(func.count(Company.company_id)))
    with_website = await db.scalar(select(func.count(Company.company_id)).where(Company.website_url != None, Company.is_deleted == False))
    enriched = await db.scalar(select(func.count(Company.company_id)).where(Company.status == CompanyStatus.ENRICHED, Company.is_deleted == False))

    return templates.TemplateResponse(request, "enrichment/status.html", {
        "total_leads": total or 0,
        "leads_with_website": with_website or 0,
        "enriched_leads": enriched or 0,
        "user": get_user_context(current_user)})


# ============================================================
# Mockup Endpoints
# ============================================================

@router.get("/mockups/{company_id}", response_class=HTMLResponse)
async def mockups_for_company(
    company_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """List all mockups for a company."""
    result = await db.execute(
        select(Company).where(Company.company_id == company_id, Company.is_deleted == False)
    )
    company = result.scalar_one_or_none()

    if not company:
        return HTMLResponse("Company not found", status_code=404)

    # Get mockups with variants and approvals
    from sqlalchemy.orm import selectinload
    mockups_result = await db.execute(
        select(Mockup)
        .options(
            selectinload(Mockup.variants),
            selectinload(Mockup.approvals),
        )
        .where(Mockup.company_id == company_id)
        .order_by(Mockup.generated_at.desc())
    )
    mockups = mockups_result.scalars().all()

    return templates.TemplateResponse(request, "mockups/index.html", {
        "company": company,
        "mockups": mockups,
        "user": get_user_context(current_user)})


@router.get("/mockups/{mockup_id}/preview", response_class=HTMLResponse)
async def mockup_preview(
    mockup_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Preview a mockup."""
    from sqlalchemy.orm import selectinload
    result = await db.execute(
        select(Mockup)
        .options(
            selectinload(Mockup.variants),
            selectinload(Mockup.approvals),
            selectinload(Mockup.company)
        )
        .where(Mockup.mockup_id == mockup_id)
    )
    mockup = result.scalar_one_or_none()

    if not mockup:
        return HTMLResponse("Mockup not found", status_code=404)

    return templates.TemplateResponse(request, "mockups/preview.html", {
        "mockup": mockup,
        "user": get_user_context(current_user)})


@router.get("/mockups/{mockup_id}/edit", response_class=HTMLResponse)
async def mockup_edit(
    mockup_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Edit a mockup."""
    from sqlalchemy.orm import selectinload
    result = await db.execute(
        select(Mockup)
        .options(
            selectinload(Mockup.company)
        )
        .where(Mockup.mockup_id == mockup_id)
    )
    mockup = result.scalar_one_or_none()

    if not mockup:
        return HTMLResponse("Mockup not found", status_code=404)

    generator = MockupGenerator()
    template_config = generator.get_template_config(mockup.niche_template)
    colors = template_config.get("colors", generator.template_configs["trades"]["colors"])

    return templates.TemplateResponse(request, "mockups/edit.html", {
        "mockup": mockup,
        "user": get_user_context(current_user),
        "primary_color": colors.get("primary", "#0ea5e9"),
        "secondary_color": colors.get("secondary", "#64748b"),
        "accent_color": colors.get("accent", "#f59e0b")})


@router.put("/mockups/{mockup_id}/update", response_class=HTMLResponse)
async def mockup_update(
    mockup_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Update a mockup with new customizations."""
    from sqlalchemy.orm import selectinload
    result = await db.execute(
        select(Mockup)
        .options(
            selectinload(Mockup.company)
        )
        .where(Mockup.mockup_id == mockup_id)
    )
    mockup = result.scalar_one_or_none()

    if not mockup:
        return HTMLResponse("Mockup not found", status_code=404)

    form = await request.form()
    customizations = {
        "business_name": form.get("business_name"),
        "city": form.get("city"),
        "province": form.get("province"),
        "phone_e164": form.get("phone_e164"),
        "email": form.get("email"),
        "address": form.get("address"),
        "website_url": form.get("website_url"),
        "primary_color": form.get("primary_color"),
        "secondary_color": form.get("secondary_color"),
        "accent_color": form.get("accent_color"),
        "hero_subtitle": form.get("hero_subtitle"),
        "footer_tagline": form.get("footer_tagline"),
        "meta_description": form.get("meta_description"),
        "niche_template": form.get("niche_template"),
    }
    # Remove None values
    customizations = {k: v for k, v in customizations.items() if v is not None and v != ""}

    generator = MockupGenerator()
    await generator.update_mockup(mockup_id, customizations)

    # Reload mockup
    await db.refresh(mockup)
    result = await db.execute(
        select(Mockup)
        .options(
            selectinload(Mockup.company)
        )
        .where(Mockup.mockup_id == mockup_id)
    )
    mockup = result.scalar_one_or_none()

    template_config = generator.get_template_config(mockup.niche_config.niche_template)
    colors = template_config.get("colors", generator.template_configs["trades"]["colors"])

    # Return updated preview iframe content
    company = mockup.company
    preview_html = generator._render_mockup(
        company,
        template_config,
        customizations=customizations,
        edit_mode=False,
    )

    return HTMLResponse(preview_html)


@router.get("/mockups/{mockup_id}/variants", response_class=HTMLResponse)
async def mockup_variants(
    mockup_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Manage A/B variants for a mockup."""
    from sqlalchemy.orm import selectinload
    result = await db.execute(
        select(Mockup)
        .options(
            selectinload(Mockup.variants),
            selectinload(Mockup.company)
        )
        .where(Mockup.mockup_id == mockup_id)
    )
    mockup = result.scalar_one_or_none()

    if not mockup:
        return HTMLResponse("Mockup not found", status_code=404)

    return templates.TemplateResponse(request, "mockups/variants.html", {
        "mockup": mockup,
        "user": get_user_context(current_user)})


@router.post("/mockups/{mockup_id}/variants", response_class=HTMLResponse)
async def mockup_create_variants(
    mockup_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Create new A/B variants."""
    form = await request.form()
    variant_count = int(form.get("variant_count", 2))

    from sqlalchemy.orm import selectinload
    result = await db.execute(
        select(Mockup)
        .options(
            selectinload(Mockup.variants),
            selectinload(Mockup.company)
        )
        .where(Mockup.mockup_id == mockup_id)
    )
    mockup = result.scalar_one_or_none()

    if not mockup:
        return HTMLResponse("Mockup not found", status_code=404)

    # Check existing variants
    from sqlalchemy import func
    existing_count = await db.scalar(
        select(func.count(MockupVariant.variant_id)).where(MockupVariant.mockup_id == mockup_id)
    )
    if existing_count + variant_count > 4:
        return HTMLResponse("Maximum 4 variants allowed (A + 3)", status_code=400)

    generator = MockupGenerator()
    template_config = generator.get_template_config(mockup.niche_template)
    mockup_dir = generator.storage_path / mockup.slug

    variants = generator._generate_variants(
        mockup.company, template_config, mockup_id, variant_count, mockup_dir
    )

    for variant in variants:
        db.add(variant)

    await db.commit()

    # Reload with new variants
    result = await db.execute(
        select(Mockup)
        .options(
            selectinload(Mockup.variants),
            selectinload(Mockup.company)
        )
        .where(Mockup.mockup_id == mockup_id)
    )
    mockup = result.scalar_one_or_none()

    return templates.TemplateResponse(request, "mockups/_variants_list.html", {
        "mockup": mockup})


@router.delete("/mockups/{mockup_id}/variants/{variant_id}", response_class=HTMLResponse)
async def mockup_delete_variant(
    mockup_id: str,
    variant_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Delete a variant."""
    result = await db.execute(
        select(MockupVariant).where(
            MockupVariant.variant_id == variant_id,
            MockupVariant.mockup_id == mockup_id
        )
    )
    variant = result.scalar_one_or_none()

    if not variant:
        return HTMLResponse("Variant not found", status_code=404)

    await db.delete(variant)
    await db.commit()

    # Reload mockup
    from sqlalchemy.orm import selectinload
    result = await db.execute(
        select(Mockup)
        .options(
            selectinload(Mockup.variants),
            selectinload(Mockup.company)
        )
        .where(Mockup.mockup_id == mockup_id)
    )
    mockup = result.scalar_one_or_none()

    return templates.TemplateResponse(request, "mockups/_variants_list.html", {
        "mockup": mockup})


@router.post("/mockups/{mockup_id}/variants/{variant_id}/declare-winner", response_class=HTMLResponse)
async def mockup_declare_winner(
    mockup_id: str,
    variant_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Declare a variant as winner (becomes new base)."""
    # Get the variant
    result = await db.execute(
        select(MockupVariant).where(
            MockupVariant.variant_id == variant_id,
            MockupVariant.mockup_id == mockup_id
        )
    )
    variant = result.scalar_one_or_none()

    if not variant:
        return HTMLResponse("Variant not found", status_code=404)

    # Get the main mockup
    result = await db.execute(
        select(Mockup).where(Mockup.mockup_id == mockup_id)
    )
    mockup = result.scalar_one_or_none()

    if not mockup:
        return HTMLResponse("Mockup not found", status_code=404)

    # Swap: variant becomes new base, old base becomes a variant
    generator = MockupGenerator()

    # Copy variant HTML to main
    import shutil
    variant_path = generator.storage_path / variant.html_path
    main_path = generator.storage_path / mockup.html_path
    shutil.copy2(variant_path, main_path)

    # Update main mockup record
    mockup.html_path = variant.html_path
    mockup.updated_at = datetime.utcnow()

    # Mark variant as winner, unmark others
    variants_result = await db.execute(
        select(MockupVariant).where(MockupVariant.mockup_id == mockup_id)
    )
    all_variants = variants_result.scalars().all()
    for v in all_variants:
        v.is_winner = (v.variant_id == variant_id)

    await db.commit()

    # Reload
    result = await db.execute(
        select(Mockup)
        .options(
            selectinload(Mockup.variants),
            selectinload(Mockup.company)
        )
        .where(Mockup.mockup_id == mockup_id)
    )
    mockup = result.scalar_one_or_none()

    return templates.TemplateResponse(request, "mockups/_variants_list.html", {
        "mockup": mockup})


@router.get("/mockups/{mockup_id}/approval", response_class=HTMLResponse)
async def mockup_approval(
    mockup_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Approval workflow page."""
    from sqlalchemy.orm import selectinload
    result = await db.execute(
        select(Mockup)
        .options(
            selectinload(Mockup.variants),
            selectinload(Mockup.approvals),
            selectinload(Mockup.company)
        )
        .where(Mockup.mockup_id == mockup_id)
    )
    mockup = result.scalar_one_or_none()

    if not mockup:
        return HTMLResponse("Mockup not found", status_code=404)

    return templates.TemplateResponse(request, "mockups/approval.html", {
        "mockup": mockup,
        "user": get_user_context(current_user)})


@router.post("/mockups/{mockup_id}/approve", response_class=HTMLResponse)
async def mockup_approve_action(
    mockup_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Approve/reject/request changes for a mockup."""
    form = await request.form()
    status = form.get("status", "approved")
    feedback = form.get("feedback")
    requested_changes = form.get("requested_changes")

    from sqlalchemy.orm import selectinload
    result = await db.execute(
        select(Mockup)
        .options(
            selectinload(Mockup.variants),
            selectinload(Mockup.approvals),
            selectinload(Mockup.company)
        )
        .where(Mockup.mockup_id == mockup_id)
    )
    mockup = result.scalar_one_or_none()

    if not mockup:
        return HTMLResponse("Mockup not found", status_code=404)

    # Create approval record
    approval = MockupApproval(
        mockup_id=mockup_id,
        status=status,
        requested_by=current_user.user_id,
        reviewed_by=current_user.user_id,
        reviewed_at=datetime.utcnow(),
        feedback=feedback,
        requested_changes=requested_changes.split('\n') if requested_changes else [],
    )
    db.add(approval)

    # Update mockup status
    if status == "approved":
        mockup.status = "approved"
        company = await db.get(Company, mockup.company_id)
        if company:
            company.status = CompanyStatus.MOCKUP_APPROVED
            company.status_changed_at = datetime.utcnow()
    elif status == "rejected":
        mockup.status = "rejected"
    elif status == "changes_requested":
        mockup.status = "changes_requested"

    await db.commit()

    # Reload
    result = await db.execute(
        select(Mockup)
        .options(
            selectinload(Mockup.variants),
            selectinload(Mockup.approvals),
            selectinload(Mockup.company)
        )
        .where(Mockup.mockup_id == mockup_id)
    )
    mockup = result.scalar_one_or_none()

    # Return status card partial
    return templates.TemplateResponse(request, "mockups/_approval_status.html", {
        "mockup": mockup})


@router.get("/mockups/{mockup_id}/request-changes", response_class=HTMLResponse)
async def mockup_request_changes_form(
    mockup_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Get request changes modal."""
    return templates.TemplateResponse(request, "mockups/_request_changes_modal.html", {
        "mockup_id": mockup_id})


@router.get("/mockups/{mockup_id}/email-preview", response_class=HTMLResponse)
async def mockup_email_preview(
    mockup_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Email preview with template selection."""
    from sqlalchemy.orm import selectinload
    result = await db.execute(
        select(Mockup)
        .options(
            selectinload(Mockup.company)
        )
        .where(Mockup.mockup_id == mockup_id)
    )
    mockup = result.scalar_one_or_none()

    if not mockup:
        return HTMLResponse("Mockup not found", status_code=404)

    # Get form params
    template_name = request.query_params.get("template_name", "introduction")
    your_name = request.query_params.get("your_name", current_user.full_name)
    mockup_url = request.query_params.get("mockup_url")

    # Build public mockup URL
    base_url = "http://localhost:8000"
    public_mockup_url = f"{base_url}/m/{mockup.slug}"
    final_mockup_url = mockup_url or public_mockup_url

    from apps.mockups import generate_email_from_mockup, parse_email_template, generate_email_html

    email_content = generate_email_from_mockup(
        template_name=template_name,
        business_name=mockup.company.business_name,
        city=mockup.company.city,
        owner_name=mockup.company.owner_name or "there",
        your_name=your_name,
        mockup_public_url=final_mockup_url,
    )

    parsed = parse_email_template(email_content)
    email_html = generate_email_html(parsed["subject"], parsed["body"], final_mockup_url)

    return templates.TemplateResponse(request, "mockups/email_preview.html", {
        "mockup": mockup,
        "user": get_user_context(current_user),
        "selected_template": template_name,
        "your_name": your_name,
        "mockup_url": mockup_url,
        "public_mockup_url": public_mockup_url,
        "email_html": email_html})


@router.post("/mockups/{mockup_id}/email-preview", response_class=HTMLResponse)
async def mockup_email_preview_post(
    mockup_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Handle email preview form submission (HTMX)."""
    form = await request.form()
    template_name = form.get("template_name", "introduction")
    your_name = form.get("your_name", current_user.full_name)
    mockup_url = form.get("mockup_url")

    from sqlalchemy.orm import selectinload
    result = await db.execute(
        select(Mockup)
        .options(
            selectinload(Mockup.company)
        )
        .where(Mockup.mockup_id == mockup_id)
    )
    mockup = result.scalar_one_or_none()

    if not mockup:
        return HTMLResponse("Mockup not found", status_code=404)

    base_url = "http://localhost:8000"
    public_mockup_url = f"{base_url}/m/{mockup.slug}"
    final_mockup_url = mockup_url or public_mockup_url

    from apps.mockups import generate_email_from_mockup, parse_email_template, generate_email_html

    email_content = generate_email_from_mockup(
        template_name=template_name,
        business_name=mockup.company.business_name,
        city=mockup.company.city,
        owner_name=mockup.company.owner_name or "there",
        your_name=your_name,
        mockup_public_url=final_mockup_url,
    )

    parsed = parse_email_template(email_content)
    email_html = generate_email_html(parsed["subject"], parsed["body"], final_mockup_url)

    return HTMLResponse(email_html)