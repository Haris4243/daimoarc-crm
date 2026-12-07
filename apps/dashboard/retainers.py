"""Retainers router for DaimoArc CRM - Monthly retainers with renewals."""
from datetime import datetime, timedelta
from typing import Optional, List
from uuid import uuid4

from fastapi import APIRouter, Request, Depends, Form, Query, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select, func, and_, or_, case
from sqlalchemy.orm import joinedload, selectinload

from apps.dashboard.auth import get_current_user, require_auth
from apps.api.database import get_db
from apps.api.models.crm import Retainer, Project
from apps.api.models import Company

router = APIRouter(prefix="/retainers", tags=["retainers"])
templates = Jinja2Templates(directory="apps/dashboard/templates")


@router.get("", response_class=HTMLResponse)
async def retainers_list(
    request: Request,
    status: Optional[str] = Query(None),
    company_id: Optional[str] = Query(None),
    renewal_due_soon: bool = Query(False),
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=1, le=100),
    db=Depends(get_db),
    user=Depends(get_current_user),
):
    """List all retainers with filters."""
    from apps.api.models.crm import RetainerStatus

    stmt = select(Retainer).options(
        joinedload(Retainer.project).joinedload(Project.company),
    )

    # Apply filters
    if status:
        try:
            status_enum = RetainerStatus(status)
            stmt = stmt.where(Retainer.status == status_enum)
        except ValueError:
            pass

    if company_id:
        stmt = stmt.where(Retainer.company_id == company_id)

    if renewal_due_soon:
        # Due in next 14 days
        cutoff = datetime.utcnow() + timedelta(days=14)
        stmt = stmt.where(
            and_(
                Retainer.status == RetainerStatus.ACTIVE,
                Retainer.next_charge_date <= cutoff,
            )
        )

    # Order by next charge date (soonest first)
    stmt = stmt.order_by(Retainer.next_charge_date.asc().nullslast(), Retainer.created_at.desc())

    # Pagination
    offset = (page - 1) * per_page
    stmt = stmt.offset(offset).limit(per_page)

    result = await db.execute(stmt)
    retainers = result.scalars().unique().all()

    # Get total count
    count_stmt = select(func.count(Retainer.retainer_id))
    if status:
        try:
            status_enum = RetainerStatus(status)
            count_stmt = count_stmt.where(Retainer.status == status_enum)
        except ValueError:
            pass
    if company_id:
        count_stmt = count_stmt.where(Retainer.company_id == company_id)
    if renewal_due_soon:
        cutoff = datetime.utcnow() + timedelta(days=14)
        count_stmt = count_stmt.where(
            and_(
                Retainer.status == RetainerStatus.ACTIVE,
                Retainer.next_charge_date <= cutoff,
            )
        )
    total = (await db.execute(count_stmt)).scalar()

    total_pages = (total + per_page - 1) // per_page

    # Calculate MRR (Monthly Recurring Revenue)
    now = datetime.utcnow()
    month_start = datetime(now.year, now.month, 1)
    if now.month == 12:
        month_end = datetime(now.year + 1, 1, 1)
    else:
        month_end = datetime(now.year, now.month + 1, 1)

    mrr_stmt = select(func.sum(Retainer.monthly_amount_eur)).where(
        and_(
            Retainer.status == RetainerStatus.ACTIVE,
            or_(
                Retainer.next_charge_date >= month_start,
                Retainer.next_charge_date.is_(None),
            ),
        )
    )
    mrr_result = await db.execute(mrr_stmt)
    mrr = mrr_result.scalar() or 0.0

    # ARR (Annual Recurring Revenue)
    arr = mrr * 12

    return templates.TemplateResponse(
        "retainers/list.html",
        {
            "request": request,
            "user": user,
            "retainers": retainers,
            "status_filter": status,
            "company_id_filter": company_id,
            "renewal_due_soon": renewal_due_soon,
            "statuses": list(RetainerStatus),
            "page": page,
            "total_pages": total_pages,
            "total": total,
            "per_page": per_page,
            "mrr": mrr,
            "arr": arr,
        },
    )


@router.get("/{retainer_id}", response_class=HTMLResponse)
async def retainer_detail(
    request: Request,
    retainer_id: str,
    db=Depends(get_db),
    user=Depends(get_current_user),
):
    """Retainer detail page."""
    from apps.api.models.crm import RetainerStatus

    stmt = select(Retainer).options(
        joinedload(Retainer.project).joinedload(Project.company),
    ).where(Retainer.retainer_id == retainer_id)

    result = await db.execute(stmt)
    retainer = result.scalars().unique().first()

    if not retainer:
        raise HTTPException(status_code=404, detail="Retainer not found")

    # Calculate days until renewal
    days_until_renewal = None
    if retainer.next_charge_date:
        delta = retainer.next_charge_date - datetime.utcnow()
        days_until_renewal = delta.days

    return templates.TemplateResponse(
        "retainers/detail.html",
        {
            "request": request,
            "user": user,
            "retainer": retainer,
            "statuses": list(RetainerStatus),
            "days_until_renewal": days_until_renewal,
        },
    )


@router.post("/{retainer_id}/update-status", response_class=HTMLResponse)
async def update_retainer_status(
    request: Request,
    retainer_id: str,
    status: str = Form(...),
    next_charge_date: Optional[str] = Form(None),
    db=Depends(get_db),
    user=Depends(get_current_user),
):
    """Update retainer status (HTMX)."""
    from apps.api.models.crm import RetainerStatus

    stmt = select(Retainer).where(Retainer.retainer_id == retainer_id)
    result = await db.execute(stmt)
    retainer = result.scalars().first()

    if not retainer:
        raise HTTPException(status_code=404, detail="Retainer not found")

    try:
        new_status = RetainerStatus(status)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid status")

    old_status = retainer.status
    retainer.status = new_status

    if next_charge_date:
        retainer.next_charge_date = datetime.fromisoformat(next_charge_date)

    await db.commit()
    await db.refresh(retainer)

    # Return updated status badge
    return templates.TemplateResponse(
        "retainers/_status_badge.html",
        {"request": request, "retainer": retainer},
    )


@router.get("/project/{project_id}", response_class=HTMLResponse)
async def project_retainers(
    request: Request,
    project_id: str,
    db=Depends(get_db),
    user=Depends(get_current_user),
):
    """Get retainers for a project (for HTMX partial in project detail)."""
    from apps.api.models.crm import RetainerStatus

    stmt = select(Retainer).where(Retainer.project_id == project_id).order_by(Retainer.next_charge_date)
    result = await db.execute(stmt)
    retainers = result.scalars().all()

    # Calculate project MRR
    now = datetime.utcnow()
    month_start = datetime(now.year, now.month, 1)
    if now.month == 12:
        month_end = datetime(now.year + 1, 1, 1)
    else:
        month_end = datetime(now.year, now.month + 1, 1)

    active_retainers = [r for r in retainers if r.status == RetainerStatus.ACTIVE]
    project_mrr = sum(r.monthly_amount_eur for r in active_retainers)

    return templates.TemplateResponse(
        "retainers/_project_retainers.html",
        {
            "request": request,
            "retainers": retainers,
            "project_id": project_id,
            "project_mrr": project_mrr,
        },
    )


@router.post("/project/{project_id}/add", response_class=HTMLResponse)
async def add_retainer(
    request: Request,
    project_id: str,
    company_id: str = Form(...),
    service_type: str = Form(...),
    monthly_amount_eur: float = Form(...),
    next_charge_date: str = Form(...),
    status: str = Form("active"),
    notes: Optional[str] = Form(None),
    db=Depends(get_db),
    user=Depends(get_current_user),
):
    """Add a retainer to a project."""
    from apps.api.models.crm import RetainerStatus

    stmt = select(Project).where(Project.project_id == project_id)
    result = await db.execute(stmt)
    project = result.scalars().first()

    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    try:
        status_enum = RetainerStatus(status)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid status")

    parsed_next_charge = datetime.fromisoformat(next_charge_date)

    retainer = Retainer(
        retainer_id=str(uuid4()),
        project_id=project_id,
        company_id=company_id,
        service_type=service_type,
        monthly_amount_eur=monthly_amount_eur,
        next_charge_date=parsed_next_charge,
        status=status_enum,
        notes=notes,
    )

    db.add(retainer)
    await db.commit()
    await db.refresh(retainer)

    # Return updated retainer list for project detail
    stmt = select(Retainer).where(Retainer.project_id == project_id).order_by(Retainer.next_charge_date)
    result = await db.execute(stmt)
    retainers = result.scalars().all()

    # Calculate project MRR
    now = datetime.utcnow()
    month_start = datetime(now.year, now.month, 1)
    if now.month == 12:
        month_end = datetime(now.year + 1, 1, 1)
    else:
        month_end = datetime(now.year, now.month + 1, 1)

    active_retainers = [r for r in retainers if r.status == RetainerStatus.ACTIVE]
    project_mrr = sum(r.monthly_amount_eur for r in active_retainers)

    return templates.TemplateResponse(
        "retainers/_project_retainers.html",
        {
            "request": request,
            "retainers": retainers,
            "project_id": project_id,
            "project_mrr": project_mrr,
        },
    )