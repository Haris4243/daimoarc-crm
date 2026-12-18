"""Retainers router for DaimoArc CRM - Monthly retainers with renewals."""
from datetime import datetime, timedelta
from typing import Optional
from uuid import uuid4

from fastapi import APIRouter, Request, Depends, Form, Query, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select, func, and_, or_, case
from sqlalchemy.orm import joinedload
from sqlalchemy.ext.asyncio import AsyncSession

from apps.dashboard.auth import require_auth, get_user_context
from apps.api.database import get_db
from apps.api.models.crm import Retainer
from apps.api.models import Company, User

router = APIRouter(prefix="/retainers", tags=["retainers"])
templates = Jinja2Templates(directory="apps/dashboard/templates")


@router.get("", response_class=HTMLResponse)
async def retainers_list(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
    status: Optional[str] = Query(None),
    company_id: Optional[str] = Query(None),
    renewal_due_soon: bool = Query(False),
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=1, le=100),
):
    """List all retainers with filters."""
    from apps.api.models.crm import RetainerStatus

    stmt = select(Retainer).options(
        joinedload(Retainer.company),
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
        "retainers/list.html",
        {
            "request": request,
            "user": get_user_context(current_user),
            "stats": stats,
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
            "RetainerStatus": RetainerStatus,
            "now": datetime.utcnow(),
            "renewal_due_cutoff": datetime.utcnow() + timedelta(days=14),
        },
    )


@router.get("/{retainer_id}", response_class=HTMLResponse)
async def retainer_detail(
    request: Request,
    retainer_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Retainer detail page."""
    from apps.api.models.crm import RetainerStatus

    stmt = select(Retainer).options(
        joinedload(Retainer.company),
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
        "retainers/detail.html",
        {
            "request": request,
            "user": get_user_context(current_user),
            "stats": stats,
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
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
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

    retainer.status = new_status

    if next_charge_date:
        retainer.next_charge_date = datetime.fromisoformat(next_charge_date)

    await db.commit()
    await db.refresh(retainer)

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
        "retainers/_status_badge.html",
        {"request": request, "retainer": retainer, "stats": stats, "user": get_user_context(current_user)},
    )


@router.post("/create", response_class=HTMLResponse)
async def create_retainer(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
    company_id: str = Form(...),
    service: str = Form(...),
    monthly_amount_eur: float = Form(...),
    start_date: Optional[str] = Form(None),
    renewal_date: Optional[str] = Form(None),
    next_charge_date: str = Form(...),
    status: str = Form("active"),
):
    """Create a new retainer."""
    from apps.api.models.crm import RetainerStatus

    # Verify company exists
    company_result = await db.execute(select(Company).where(Company.company_id == company_id))
    company = company_result.scalar_one_or_none()
    if not company:
        raise HTTPException(status_code=400, detail="Company not found")

    try:
        status_enum = RetainerStatus(status)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid status")

    parsed_start = datetime.fromisoformat(start_date) if start_date else None
    parsed_renewal = datetime.fromisoformat(renewal_date) if renewal_date else None
    parsed_next_charge = datetime.fromisoformat(next_charge_date)

    retainer = Retainer(
        retainer_id=str(uuid4()),
        company_id=company_id,
        service=service,
        monthly_amount_eur=monthly_amount_eur,
        start_date=parsed_start,
        renewal_date=parsed_renewal,
        next_charge_date=parsed_next_charge,
        status=status_enum,
    )

    db.add(retainer)
    await db.commit()
    await db.refresh(retainer)

    # Return updated retainer list
    stmt = select(Retainer).options(joinedload(Retainer.company)).order_by(Retainer.next_charge_date)
    result = await db.execute(stmt)
    retainers = result.scalars().all()

    return templates.TemplateResponse(
        request,
        "retainers/_list.html",
        {
            "request": request,
            "retainers": retainers,
            "user": get_user_context(current_user),
        },
    )


# Removed: project_retainers endpoint - Retainer model no longer has project_id relationship