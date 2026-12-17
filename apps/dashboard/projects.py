"""Projects router for DaimoArc CRM - Projects, Milestones, Deliveries."""
from datetime import datetime, timedelta
from typing import Optional, List
from uuid import uuid4

from fastapi import APIRouter, Request, Depends, Form, Query, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select, func, and_, or_
from sqlalchemy.orm import selectinload, joinedload

from apps.dashboard.auth import get_current_user, require_auth, get_user_context
from apps.api.database import get_db
from apps.api.models.crm import Project, Milestone, ProjectStatus, Deal
from apps.api.models import Company, User
from apps.api.models.enums import PaymentStatus
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/projects", tags=["projects"])
templates = Jinja2Templates(directory="apps/dashboard/templates")


@router.get("", response_class=HTMLResponse)
async def projects_list(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
    status: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=1, le=100),
):
    """List all projects with optional status filter."""
    stmt = select(Project).options(
        joinedload(Project.company),
        joinedload(Project.deal),
        selectinload(Project.milestones),
        selectinload(Project.payments),
    )

    if status:
        try:
            status_enum = ProjectStatus(status)
            stmt = stmt.where(Project.status == status_enum)
        except ValueError:
            pass

    # Order by most recent first
    stmt = stmt.order_by(Project.created_at.desc())

    # Pagination
    offset = (page - 1) * per_page
    stmt = stmt.offset(offset).limit(per_page)

    result = await db.execute(stmt)
    projects = result.scalars().unique().all()

    # Get total count for pagination
    count_stmt = select(func.count(Project.project_id))
    if status:
        try:
            status_enum = ProjectStatus(status)
            count_stmt = count_stmt.where(Project.status == status_enum)
        except ValueError:
            pass
    total = (await db.execute(count_stmt)).scalar()

    total_pages = (total + per_page - 1) // per_page

    # Get stats for header
    total_leads = await db.scalar(select(func.count(Company.company_id)).where(Company.is_deleted == False))
    tier_a = await db.scalar(select(func.count(Company.company_id)).where(and_(Company.tier == "A", Company.is_deleted == False)))
    tier_b = await db.scalar(select(func.count(Company.company_id)).where(and_(Company.tier == "B", Company.is_deleted == False)))

    stats = {
        "total_leads": total_leads or 0,
        "tier_a": tier_a or 0,
        "tier_b": tier_b or 0,
    }

    return templates.TemplateResponse(
        request,
        "projects/list.html",
        {
            "request": request,
            "user": get_user_context(current_user),
            "stats": stats,
            "projects": projects,
            "status_filter": status,
            "statuses": list(ProjectStatus),
            "page": page,
            "total_pages": total_pages,
            "total": total,
            "per_page": per_page,
            "now": datetime.utcnow(),
        },
    )


@router.get("/create", response_class=HTMLResponse)
async def create_project_form(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
    deal_id: Optional[str] = Query(None),
):
    """Show create project form, optionally pre-filled from a won deal."""
    deal = None
    company = None
    companies = []

    if deal_id:
        stmt = select(Deal).options(
            joinedload(Deal.company),
            joinedload(Deal.contact),
        ).where(Deal.deal_id == deal_id)
        result = await db.execute(stmt)
        deal = result.scalars().unique().first()
        if deal:
            company = deal.company
    else:
        stmt = select(Company).where(Company.is_deleted == False).order_by(Company.business_name)
        result = await db.execute(stmt)
        companies = result.scalars().all()

    total_leads = await db.scalar(select(func.count(Company.company_id)).where(Company.is_deleted == False))
    tier_a = await db.scalar(select(func.count(Company.company_id)).where(and_(Company.tier == "A", Company.is_deleted == False)))
    tier_b = await db.scalar(select(func.count(Company.company_id)).where(and_(Company.tier == "B", Company.is_deleted == False)))
    stats = {"total_leads": total_leads or 0, "tier_a": tier_a or 0, "tier_b": tier_b or 0}

    return templates.TemplateResponse(
        request,
        "projects/create.html",
        {
            "request": request,
            "user": get_user_context(current_user),
            "stats": stats,
            "deal": deal,
            "company": company,
            "companies": companies,
            "statuses": list(ProjectStatus),
            "ProjectStatus": ProjectStatus,
            "now": datetime.utcnow(),
        },
    )


@router.get("/{project_id}", response_class=HTMLResponse)
async def project_detail(
    request: Request,
    project_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Project detail with milestones, payments, retainers."""
    stmt = select(Project).options(
        joinedload(Project.company),
        joinedload(Project.deal),
        selectinload(Project.milestones),
        selectinload(Project.payments),
    ).where(Project.project_id == project_id)

    result = await db.execute(stmt)
    project = result.scalars().unique().first()

    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    # Calculate progress
    total_milestones = len(project.milestones)
    completed_milestones = sum(1 for m in project.milestones if m.done_at)
    progress_pct = int((completed_milestones / total_milestones * 100)) if total_milestones > 0 else 0

    # Calculate payment totals
    total_payments = sum(p.amount_eur for p in project.payments)
    paid_payments = sum(p.amount_eur for p in project.payments if p.status == PaymentStatus.PAID)
    pending_payments = sum(p.amount_eur for p in project.payments if p.status == PaymentStatus.PENDING)
    overdue_payments = sum(p.amount_eur for p in project.payments if p.status == PaymentStatus.OVERDUE)

    # Get stats for header
    total_leads = await db.scalar(select(func.count(Company.company_id)).where(Company.is_deleted == False))
    tier_a = await db.scalar(select(func.count(Company.company_id)).where(and_(Company.tier == "A", Company.is_deleted == False)))
    tier_b = await db.scalar(select(func.count(Company.company_id)).where(and_(Company.tier == "B", Company.is_deleted == False)))

    stats = {
        "total_leads": total_leads or 0,
        "tier_a": tier_a or 0,
        "tier_b": tier_b or 0,
    }

    return templates.TemplateResponse(
        request,
        "projects/detail.html",
        {
            "request": request,
            "user": get_user_context(current_user),
            "stats": stats,
            "project": project,
            "statuses": list(ProjectStatus),
            "total_milestones": total_milestones,
            "completed_milestones": completed_milestones,
            "progress_pct": progress_pct,
            "total_payments": total_payments,
            "paid_payments": paid_payments,
            "pending_payments": pending_payments,
            "overdue_payments": overdue_payments,
            "ProjectStatus": ProjectStatus,
            "now": datetime.utcnow(),
        },
    )


@router.post("/create", response_class=HTMLResponse)
async def create_project(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
    deal_id: Optional[str] = Form(None),
    company_id: Optional[str] = Form(None),
    name: str = Form(...),
    status: str = Form(ProjectStatus.ONBOARDING.value),
    start_date: Optional[str] = Form(None),
    due_date: Optional[str] = Form(None),
    domain_name: Optional[str] = Form(None),
    hosting_notes: Optional[str] = Form(None),
    credentials_ref: Optional[str] = Form(None),
):
    """Create a new project."""
    # Validate required fields
    if not deal_id and not company_id:
        # Get stats for header
        total_leads = await db.scalar(select(func.count(Company.company_id)).where(Company.is_deleted == False))
        tier_a = await db.scalar(select(func.count(Company.company_id)).where(and_(Company.tier == "A", Company.is_deleted == False)))
        tier_b = await db.scalar(select(func.count(Company.company_id)).where(and_(Company.tier == "B", Company.is_deleted == False)))

        stats = {
            "total_leads": total_leads or 0,
            "tier_a": tier_a or 0,
            "tier_b": tier_b or 0,
        }

        return templates.TemplateResponse(
            request,
            "projects/create.html",
            {
                "request": request,
                "user": get_user_context(current_user),
                "stats": stats,
                "error": "Either deal_id or company_id is required",
                "statuses": list(ProjectStatus),
            },
            status_code=400,
        )

    # If deal_id provided, get company from deal
    deal = None
    if deal_id:
        stmt = select(Deal).where(Deal.deal_id == deal_id)
        result = await db.execute(stmt)
        deal = result.scalars().first()
        if not deal:
            # Get stats for header
            total_leads = await db.scalar(select(func.count(Company.company_id)).where(Company.is_deleted == False))
            tier_a = await db.scalar(select(func.count(Company.company_id)).where(and_(Company.tier == "A", Company.is_deleted == False)))
            tier_b = await db.scalar(select(func.count(Company.company_id)).where(and_(Company.tier == "B", Company.is_deleted == False)))

            stats = {
                "total_leads": total_leads or 0,
                "tier_a": tier_a or 0,
                "tier_b": tier_b or 0,
            }

            return templates.TemplateResponse(
                request,
                "projects/create.html",
                {
                    "request": request,
                    "user": get_user_context(current_user),
                    "stats": stats,
                    "error": "Deal not found",
                    "statuses": list(ProjectStatus),
                },
                status_code=400,
            )
        company_id = deal.company_id

        # Check if project already exists for this deal
        stmt = select(Project).where(Project.deal_id == deal_id)
        result = await db.execute(stmt)
        existing = result.scalars().first()
        if existing:
            # Get stats for header
            total_leads = await db.scalar(select(func.count(Company.company_id)).where(Company.is_deleted == False))
            tier_a = await db.scalar(select(func.count(Company.company_id)).where(and_(Company.tier == "A", Company.is_deleted == False)))
            tier_b = await db.scalar(select(func.count(Company.company_id)).where(and_(Company.tier == "B", Company.is_deleted == False)))

            stats = {
                "total_leads": total_leads or 0,
                "tier_a": tier_a or 0,
                "tier_b": tier_b or 0,
            }

            return templates.TemplateResponse(
                request,
                "projects/create.html",
                {
                    "request": request,
                    "user": get_user_context(current_user),
                    "stats": stats,
                    "error": "Project already exists for this deal",
                    "statuses": list(ProjectStatus),
                },
                status_code=400,
            )

    # Parse dates
    parsed_start = datetime.fromisoformat(start_date) if start_date else None
    parsed_due = datetime.fromisoformat(due_date) if due_date else None

    # Create project
    project = Project(
        project_id=str(uuid4()),
        deal_id=deal_id,
        company_id=company_id,
        name=name,
        status=ProjectStatus(status),
        start_date=parsed_start,
        due_date=parsed_due,
        domain_name=domain_name,
        hosting_notes=hosting_notes,
        credentials_ref=credentials_ref,
    )

    db.add(project)

    # If created from deal, update deal closed_at
    if deal:
        deal.closed_at = datetime.utcnow()

    await db.commit()
    await db.refresh(project)

    # Redirect to project detail
    return RedirectResponse(url=f"/projects/{project.project_id}", status_code=303)


@router.post("/{project_id}/update-status", response_class=HTMLResponse)
async def update_project_status(
    request: Request,
    project_id: str,
    status: str = Form(...),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Update project status (HTMX)."""
    stmt = select(Project).where(Project.project_id == project_id)
    result = await db.execute(stmt)
    project = result.scalars().first()

    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    try:
        new_status = ProjectStatus(status)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid status")

    old_status = project.status
    project.status = new_status

    # If moving to LIVE, set delivered_at
    if new_status == ProjectStatus.LIVE and old_status != ProjectStatus.LIVE:
        project.delivered_at = datetime.utcnow()

    await db.commit()
    await db.refresh(project)

    # Get stats for header
    total_leads = await db.scalar(select(func.count(Company.company_id)).where(Company.is_deleted == False))
    tier_a = await db.scalar(select(func.count(Company.company_id)).where(and_(Company.tier == "A", Company.is_deleted == False)))
    tier_b = await db.scalar(select(func.count(Company.company_id)).where(and_(Company.tier == "B", Company.is_deleted == False)))

    stats = {
        "total_leads": total_leads or 0,
        "tier_a": tier_a or 0,
        "tier_b": tier_b or 0,
    }

    # Return updated status badge
    return templates.TemplateResponse(
        request,
        "projects/_status_badge.html",
        {"request": request, "project": project, "stats": stats, "user": get_user_context(current_user)},
    )


@router.get("/{project_id}/milestones", response_class=HTMLResponse)
async def project_milestones(
    request: Request,
    project_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Get milestones partial for HTMX."""
    stmt = select(Milestone).where(Milestone.project_id == project_id).order_by(Milestone.due_date)
    result = await db.execute(stmt)
    milestones = result.scalars().all()

    return templates.TemplateResponse(
        request,
        "projects/_milestones.html",
        {"request": request, "milestones": milestones, "project_id": project_id},
    )


@router.post("/{project_id}/milestones", response_class=HTMLResponse)
async def create_milestone(
    request: Request,
    project_id: str,
    milestone: str = Form(...),
    due_date: Optional[str] = Form(None),
    deliverable_link: Optional[str] = Form(None),
    notes: Optional[str] = Form(None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Create a new milestone."""
    stmt = select(Project).where(Project.project_id == project_id)
    result = await db.execute(stmt)
    project = result.scalars().first()

    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    parsed_due = datetime.fromisoformat(due_date) if due_date else None

    new_milestone = Milestone(
        milestone_id=str(uuid4()),
        project_id=project_id,
        milestone=milestone,
        due_date=parsed_due,
        deliverable_link=deliverable_link,
        notes=notes,
    )

    db.add(new_milestone)
    await db.commit()
    await db.refresh(new_milestone)

    # Return updated milestones list
    stmt = select(Milestone).where(Milestone.project_id == project_id).order_by(Milestone.due_date)
    result = await db.execute(stmt)
    milestones = result.scalars().all()

    return templates.TemplateResponse(
        request,
        "projects/_milestones.html",
        {"request": request, "milestones": milestones, "project_id": project_id},
    )


@router.post("/milestones/{milestone_id}/complete", response_class=HTMLResponse)
async def complete_milestone(
    request: Request,
    milestone_id: str,
    deliverable_link: Optional[str] = Form(None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Mark milestone as complete."""
    stmt = select(Milestone).where(Milestone.milestone_id == milestone_id)
    result = await db.execute(stmt)
    milestone = result.scalars().first()

    if not milestone:
        raise HTTPException(status_code=404, detail="Milestone not found")

    milestone.done_at = datetime.utcnow()
    if deliverable_link:
        milestone.deliverable_link = deliverable_link

    await db.commit()
    await db.refresh(milestone)

    # Return updated milestone
    return templates.TemplateResponse(
        request,
        "projects/_milestone_item.html",
        {"request": request, "milestone": milestone},
    )


@router.post("/milestones/{milestone_id}/reopen", response_class=HTMLResponse)
async def reopen_milestone(
    request: Request,
    milestone_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Reopen a completed milestone."""
    stmt = select(Milestone).where(Milestone.milestone_id == milestone_id)
    result = await db.execute(stmt)
    milestone = result.scalars().first()

    if not milestone:
        raise HTTPException(status_code=404, detail="Milestone not found")

    milestone.done_at = None
    await db.commit()
    await db.refresh(milestone)

    return templates.TemplateResponse(
        request,
        "projects/_milestone_item.html",
        {"request": request, "milestone": milestone},
    )


@router.post("/milestones/{milestone_id}/delete", response_class=HTMLResponse)
async def delete_milestone(
    request: Request,
    milestone_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Delete a milestone."""
    stmt = select(Milestone).where(Milestone.milestone_id == milestone_id)
    result = await db.execute(stmt)
    milestone = result.scalars().first()

    if not milestone:
        raise HTTPException(status_code=404, detail="Milestone not found")

    project_id = milestone.project_id
    await db.delete(milestone)
    await db.commit()

    # Return updated milestones list
    stmt = select(Milestone).where(Milestone.project_id == project_id).order_by(Milestone.due_date)
    result = await db.execute(stmt)
    milestones = result.scalars().all()

    return templates.TemplateResponse(
        request,
        "projects/_milestones.html",
        {"request": request, "milestones": milestones, "project_id": project_id},
    )


