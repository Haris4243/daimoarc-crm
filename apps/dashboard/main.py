from fastapi import APIRouter, Request, Depends, Query, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, or_, and_
from sqlalchemy.orm import selectinload
from typing import Optional
import math
from datetime import datetime

from apps.api.database import get_db
from apps.api.models import (
    LeadTier, NicheCategory, City, WebsiteType,
    Company, ScrapeJob, ScrapeJobStatus, CompanyStatus, CompanySize, User
)
from apps.dashboard.auth import get_current_user, require_auth

router = APIRouter()
templates = Jinja2Templates(directory="apps/dashboard/templates")

# Add custom filters to Jinja2
templates.env.filters['slugify'] = lambda x: x.lower().replace(' ', '-').replace('_', '-').replace("'", "").replace(".", "") if x else ''


def city_slug(city: City) -> str:
    """Generate slug from city name."""
    return city.name.lower().replace(' ', '-').replace("'", "").replace(".", "")


def get_user_context(user: User) -> dict:
    """Build user context for templates."""
    initials = ''.join([p[0].upper() for p in user.full_name.split()[:2]])
    return {
        "name": user.full_name,
        "email": user.email,
        "initials": initials,
    }


@router.get("/", response_class=HTMLResponse)
async def dashboard_home(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    # Get stats for header
    total_leads = await db.scalar(select(func.count(Company.id)))
    tier_a = await db.scalar(select(func.count(Company.id)).where(Company.tier == LeadTier.TIER_A))
    tier_b = await db.scalar(select(func.count(Company.id)).where(Company.tier == LeadTier.TIER_B))

    stats = {
        "total_leads": total_leads or 0,
        "tier_a": tier_a or 0,
        "tier_b": tier_b or 0,
    }

    return templates.TemplateResponse("dashboard.html", {
        "request": request,
        "stats": stats,
        "user": get_user_context(current_user),
    })


@router.get("/leads", response_class=HTMLResponse)
async def leads_index(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    # Get stats for header
    total_leads = await db.scalar(select(func.count(Company.id)).where(Company.is_deleted == False))
    tier_a = await db.scalar(select(func.count(Company.id)).where(and_(Company.tier == LeadTier.TIER_A, Company.is_deleted == False)))
    tier_b = await db.scalar(select(func.count(Company.id)).where(and_(Company.tier == LeadTier.TIER_B, Company.is_deleted == False)))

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

    return templates.TemplateResponse("leads/index.html", {
        "request": request,
        "stats": stats,
        "user": get_user_context(current_user),
        "niches": niches,
        "cities": cities,
        "statuses": statuses,
        "total": 0,
    })


@router.get("/leads/table", response_class=HTMLResponse)
async def leads_table(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=200),
    q: Optional[str] = Query(None),
    niche: Optional[str] = Query(None),
    tier: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    city: Optional[str] = Query(None),
):
    # Build query - no selectinload for enum/string columns
    query = select(Company).where(Company.is_deleted == False)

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

    return templates.TemplateResponse("leads/_table.html", {
        "request": request,
        "leads": leads,
        "total": total,
        "page": page,
        "total_pages": total_pages,
        "next_page": next_page,
        "has_more": has_more,
        "per_page": per_page,
    })


@router.get("/scraping", response_class=HTMLResponse)
async def scraping_matrix(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    # Get all active niches and cities - niches from enum
    niches = list(NicheCategory)

    cities_result = await db.execute(select(City).order_by(City.priority_rank))
    cities = cities_result.scalars().all()

    # Get scraping jobs with their results
    jobs_result = await db.execute(
        select(ScrapeJob).where(ScrapeJob.is_deleted == False)
    )
    jobs = jobs_result.scalars().all()

    # Build matrix
    matrix = {}
    city_totals = {}
    niche_totals = {niche.value: 0 for niche in niches}
    grand_total = 0

    for job in jobs:
        city_slug_key = city_slug(job.city)
        key = (city_slug_key, job.niche.value)
        status_label = job.status.value.replace('_', ' ').title()

        matrix[key] = {
            "job_id": str(job.id),
            "status": job.status.value,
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
        "running": sum(1 for j in jobs if j.status == ScrapeJobStatus.RUNNING),
        "completed_today": sum(1 for j in jobs if j.status == ScrapeJobStatus.DONE and j.finished_at and j.finished_at.date() == datetime.utcnow().date()),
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
            "slug": city_slug(city),
        })

    # Demo user (for base template)
    user = {
        "name": "Demo User",
        "email": "demo@daimoarc.it",
        "initials": "DU"
    }

    return templates.TemplateResponse("scraping/index.html", {
        "request": request,
        "niches": niches_with_labels,
        "cities": cities_with_slug,
        "matrix": matrix,
        "city_totals": city_totals,
        "niche_totals": niche_totals,
        "grand_total": grand_total,
        "stats": stats,
        "user": user,
    })


# ============================================================
# Lead Action Endpoints
# ============================================================

@router.post("/leads/{lead_id}/approve-mockup", response_class=HTMLResponse)
async def approve_mockup(
    lead_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Approve mockup and queue email for a lead."""
    result = await db.execute(select(Company).where(Company.id == lead_id, Company.is_deleted == False))
    lead = result.scalar_one_or_none()

    if not lead:
        return HTMLResponse("Lead not found", status_code=404)

    # Update status to mockup_approved
    lead.status = CompanyStatus.MOCKUP_APPROVED

    # Return updated row
    return templates.TemplateResponse("leads/_row.html", {"request": request, "lead": lead})


@router.post("/leads/{lead_id}/queue-email", response_class=HTMLResponse)
async def queue_email(
    lead_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Queue email for sending."""
    result = await db.execute(select(Company).where(Company.id == lead_id, Company.is_deleted == False))
    lead = result.scalar_one_or_none()

    if not lead:
        return HTMLResponse("Lead not found", status_code=404)

    # Update status to queued
    lead.status = CompanyStatus.QUEUED

    # Return updated row
    return templates.TemplateResponse("leads/_row.html", {"request": request, "lead": lead})


@router.post("/leads/{lead_id}/reject", response_class=HTMLResponse)
async def reject_lead(
    lead_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Reject a lead (soft delete)."""
    result = await db.execute(select(Company).where(Company.id == lead_id, Company.is_deleted == False))
    lead = result.scalar_one_or_none()

    if not lead:
        return HTMLResponse("Lead not found", status_code=404)

    # Soft delete
    lead.is_deleted = True
    lead.status = CompanyStatus.REJECTED

    # Return empty row (will be removed from table)
    return HTMLResponse("")


@router.post("/leads/{lead_id}/park", response_class=HTMLResponse)
async def park_lead(
    lead_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Park a lead (temporarily hide)."""
    result = await db.execute(select(Company).where(Company.id == lead_id, Company.is_deleted == False))
    lead = result.scalar_one_or_none()

    if not lead:
        return HTMLResponse("Lead not found", status_code=404)

    lead.status = CompanyStatus.PARKED

    return templates.TemplateResponse("leads/_row.html", {"request": request, "lead": lead})


@router.post("/leads/{lead_id}/unpark", response_class=HTMLResponse)
async def unpark_lead(
    lead_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Unpark a lead (restore to previous state)."""
    result = await db.execute(select(Company).where(Company.id == lead_id, Company.is_deleted == False))
    lead = result.scalar_one_or_none()

    if not lead:
        return HTMLResponse("Lead not found", status_code=404)

    # Restore to enriched status
    lead.status = CompanyStatus.ENRICHED

    return templates.TemplateResponse("leads/_row.html", {"request": request, "lead": lead})


@router.post("/leads/{lead_id}/delete", response_class=HTMLResponse)
async def delete_lead(
    lead_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Permanently delete a lead."""
    result = await db.execute(select(Company).where(Company.id == lead_id))
    lead = result.scalar_one_or_none()

    if not lead:
        return HTMLResponse("Lead not found", status_code=404)

    # Hard delete
    await db.delete(lead)

    return HTMLResponse("")


# Bulk actions
@router.post("/leads/bulk/approve-mockup", response_class=HTMLResponse)
async def bulk_approve_mockup(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
    lead_ids: str = Form(...),
):
    """Bulk approve mockups."""
    ids = [lid.strip() for lid in lead_ids.split(",") if lid.strip()]

    result = await db.execute(select(Company).where(Company.id.in_(ids), Company.is_deleted == False))
    leads = result.scalars().all()

    for lead in leads:
        lead.status = CompanyStatus.MOCKUP_APPROVED

    # Return updated table
    return await leads_table(request, db, current_user=current_user)


@router.post("/leads/bulk/queue-email", response_class=HTMLResponse)
async def bulk_queue_email(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
    lead_ids: str = Form(...),
):
    """Bulk queue emails."""
    ids = [lid.strip() for lid in lead_ids.split(",") if lid.strip()]

    result = await db.execute(select(Company).where(Company.id.in_(ids), Company.is_deleted == False))
    leads = result.scalars().all()

    for lead in leads:
        lead.status = CompanyStatus.QUEUED

    return await leads_table(request, db, current_user=current_user)


@router.post("/leads/bulk/park", response_class=HTMLResponse)
async def bulk_park(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
    lead_ids: str = Form(...),
):
    """Bulk park leads."""
    ids = [lid.strip() for lid in lead_ids.split(",") if lid.strip()]

    result = await db.execute(select(Company).where(Company.id.in_(ids), Company.is_deleted == False))
    leads = result.scalars().all()

    for lead in leads:
        lead.status = CompanyStatus.PARKED

    return await leads_table(request, db, current_user=current_user)


@router.post("/leads/bulk/reject", response_class=HTMLResponse)
async def bulk_reject(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
    lead_ids: str = Form(...),
):
    """Bulk reject leads."""
    ids = [lid.strip() for lid in lead_ids.split(",") if lid.strip()]

    result = await db.execute(select(Company).where(Company.id.in_(ids), Company.is_deleted == False))
    leads = result.scalars().all()

    for lead in leads:
        lead.is_deleted = True
        lead.status = CompanyStatus.REJECTED

    return await leads_table(request, db)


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
    result = await db.execute(select(ScrapeJob).where(ScrapeJob.id == job_id, ScrapeJob.is_deleted == False))
    job = result.scalar_one_or_none()

    if not job:
        return HTMLResponse("Job not found", status_code=404)

    # Update status to running
    job.status = ScrapeJobStatus.RUNNING
    job.started_at = datetime.utcnow()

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
    result = await db.execute(select(ScrapeJob).where(ScrapeJob.id == job_id, ScrapeJob.is_deleted == False))
    job = result.scalar_one_or_none()

    if not job:
        return HTMLResponse("Job not found", status_code=404)

    # Update status to failed/cancelled
    job.status = ScrapeJobStatus.FAILED
    job.error = "Cancelled by user"
    job.finished_at = datetime.utcnow()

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
    result = await db.execute(
        select(ScrapeJob).where(ScrapeJob.status == ScrapeJobStatus.PENDING, ScrapeJob.is_deleted == False)
    )
    jobs = result.scalars().all()

    for job in jobs:
        job.status = ScrapeJobStatus.RUNNING
        job.started_at = datetime.utcnow()

    return await scraping_matrix(request, db)