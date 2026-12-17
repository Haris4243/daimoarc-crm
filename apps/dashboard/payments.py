"""Payments router for DaimoArc CRM - Payment tracking, reminders, revenue summaries."""
from datetime import datetime, timedelta
from typing import Optional, List
from uuid import uuid4

from fastapi import APIRouter, Request, Depends, Form, Query, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select, func, and_, or_, case
from sqlalchemy.orm import joinedload, selectinload

from apps.dashboard.auth import get_current_user, require_auth, get_user_context
from apps.api.database import get_db
from apps.api.models.crm import Payment, Project, PaymentStatus
from apps.api.models import Company, User
from apps.api.models.enums import DealService

router = APIRouter(prefix="/payments", tags=["payments"])
templates = Jinja2Templates(directory="apps/dashboard/templates")


@router.get("", response_class=HTMLResponse)
async def payments_list(
    request: Request,
    status: Optional[str] = Query(None),
    kind: Optional[str] = Query(None),
    project_id: Optional[str] = Query(None),
    overdue_only: bool = Query(False),
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=1, le=100),
    db=Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """List all payments with filters."""
    stmt = select(Payment).options(
        joinedload(Payment.project).joinedload(Project.company),
    )

    # Apply filters
    if status:
        try:
            status_enum = PaymentStatus(status)
            stmt = stmt.where(Payment.status == status_enum)
        except ValueError:
            pass

    if kind:
        stmt = stmt.where(Payment.kind == kind)

    if project_id:
        stmt = stmt.where(Payment.project_id == project_id)

    if overdue_only:
        now = datetime.utcnow()
        stmt = stmt.where(
            and_(
                Payment.due_date < now,
                Payment.status.in_([PaymentStatus.PENDING, PaymentStatus.OVERDUE])
            )
        )

    # Order by due date (overdue first), then created
    stmt = stmt.order_by(
        case(
            (and_(Payment.due_date < datetime.utcnow(), Payment.status.in_([PaymentStatus.PENDING, PaymentStatus.OVERDUE])), 0),
            else_=1
        ),
        Payment.due_date.asc(),
        Payment.created_at.desc()
    )

    # Pagination
    offset = (page - 1) * per_page
    stmt = stmt.offset(offset).limit(per_page)

    result = await db.execute(stmt)
    payments = result.scalars().unique().all()

    # Get total count
    count_stmt = select(func.count(Payment.payment_id))
    if status:
        try:
            status_enum = PaymentStatus(status)
            count_stmt = count_stmt.where(Payment.status == status_enum)
        except ValueError:
            pass
    if kind:
        count_stmt = count_stmt.where(Payment.kind == kind)
    if project_id:
        count_stmt = count_stmt.where(Payment.project_id == project_id)
    if overdue_only:
        now = datetime.utcnow()
        count_stmt = count_stmt.where(
            and_(
                Payment.due_date < now,
                Payment.status.in_([PaymentStatus.PENDING, PaymentStatus.OVERDUE])
            )
        )
    total = (await db.execute(count_stmt)).scalar()

    total_pages = (total + per_page - 1) // per_page

    # Calculate summary stats
    now = datetime.utcnow()
    summary_stmt = select(
        func.sum(case((Payment.status == PaymentStatus.PAID, Payment.amount_eur), else_=0)).label("paid_total"),
        func.sum(case((Payment.status.in_([PaymentStatus.PENDING, PaymentStatus.OVERDUE]), Payment.amount_eur), else_=0)).label("pending_total"),
        func.sum(case((and_(Payment.status == PaymentStatus.OVERDUE, Payment.due_date < now), Payment.amount_eur), else_=0)).label("overdue_total"),
        func.count(Payment.payment_id).label("total_count"),
    )
    summary_result = await db.execute(summary_stmt)
    summary = summary_result.first()

    # MRR from retainer payments (paid retainers in current month)
    month_start = datetime(now.year, now.month, 1)
    if now.month == 12:
        month_end = datetime(now.year + 1, 1, 1)
    else:
        month_end = datetime(now.year, now.month + 1, 1)

    mrr_stmt = select(func.sum(Payment.amount_eur)).where(
        and_(
            Payment.kind == "retainer",
            Payment.status == PaymentStatus.PAID,
            Payment.paid_at >= month_start,
            Payment.paid_at < month_end,
        )
    )
    mrr_result = await db.execute(mrr_stmt)
    mrr = mrr_result.scalar() or 0.0

    # Get stats for header
    total_leads = await db.scalar(select(func.count(Company.company_id)).where(Company.is_deleted == False))
    tier_a = await db.scalar(select(func.count(Company.company_id)).where(and_(Company.tier == "A", Company.is_deleted == False)))
    tier_b = await db.scalar(select(func.count(Company.company_id)).where(and_(Company.tier == "B", Company.is_deleted == False)))

    stats = {
        "total_leads": total_leads or 0,
        "tier_a": tier_a or 0,
        "tier_b": tier_b or 0,
    }

    return templates.TemplateResponse(request, "payments/list.html", {
        "request": request,
        "user": get_user_context(current_user),
        "stats": stats,
        "payments": payments,
        "status_filter": status,
        "kind_filter": kind,
        "project_id_filter": project_id,
        "overdue_only": overdue_only,
        "statuses": list(PaymentStatus),
        "kinds": ["deposit", "milestone", "final", "retainer"],
        "page": page,
        "total_pages": total_pages,
        "total": total,
        "per_page": per_page,
        "summary": summary,
        "mrr": mrr,
    })


@router.get("/{payment_id}", response_class=HTMLResponse)
async def payment_detail(
    request: Request,
    payment_id: str,
    db=Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Payment detail page."""
    stmt = select(Payment).options(
        joinedload(Payment.project).joinedload(Project.company),
    ).where(Payment.payment_id == payment_id)

    result = await db.execute(stmt)
    payment = result.scalars().unique().first()

    if not payment:
        raise HTTPException(status_code=404, detail="Payment not found")

    # Get stats for header
    total_leads = await db.scalar(select(func.count(Company.company_id)).where(Company.is_deleted == False))
    tier_a = await db.scalar(select(func.count(Company.company_id)).where(and_(Company.tier == "A", Company.is_deleted == False)))
    tier_b = await db.scalar(select(func.count(Company.company_id)).where(and_(Company.tier == "B", Company.is_deleted == False)))

    stats = {
        "total_leads": total_leads or 0,
        "tier_a": tier_a or 0,
        "tier_b": tier_b or 0,
    }

    return templates.TemplateResponse(request, "payments/detail.html", {
        "request": request,
        "user": get_user_context(current_user),
        "stats": stats,
        "payment": payment,
        "statuses": list(PaymentStatus),
    })


@router.post("/{payment_id}/update-status", response_class=HTMLResponse)
async def update_payment_status(
    request: Request,
    payment_id: str,
    status: str = Form(...),
    paid_at: Optional[str] = Form(None),
    invoice_ref: Optional[str] = Form(None),
    db=Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Update payment status (HTMX)."""
    stmt = select(Payment).where(Payment.payment_id == payment_id)
    result = await db.execute(stmt)
    payment = result.scalars().first()

    if not payment:
        raise HTTPException(status_code=404, detail="Payment not found")

    try:
        new_status = PaymentStatus(status)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid status")

    old_status = payment.status
    payment.status = new_status

    # If marking as paid, set paid_at
    if new_status == PaymentStatus.PAID and old_status != PaymentStatus.PAID:
        if paid_at:
            payment.paid_at = datetime.fromisoformat(paid_at)
        else:
            payment.paid_at = datetime.utcnow()
    elif new_status != PaymentStatus.PAID:
        payment.paid_at = None

    if invoice_ref is not None:
        payment.invoice_ref = invoice_ref

    await db.commit()
    await db.refresh(payment)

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
        "payments/_status_badge.html",
        {"request": request, "payment": payment, "stats": stats, "user": get_user_context(current_user)},
    )


@router.get("/project/{project_id}", response_class=HTMLResponse)
async def project_payments(
    request: Request,
    project_id: str,
    db=Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Get payments for a project (for HTMX partial in project detail)."""
    stmt = select(Payment).where(Payment.project_id == project_id).order_by(Payment.due_date)
    result = await db.execute(stmt)
    payments = result.scalars().all()

    # Calculate totals
    total = sum(p.amount_eur for p in payments)
    paid = sum(p.amount_eur for p in payments if p.status == PaymentStatus.PAID)
    pending = sum(p.amount_eur for p in payments if p.status == PaymentStatus.PENDING)
    overdue = sum(p.amount_eur for p in payments if p.status == PaymentStatus.OVERDUE)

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
        "payments/_project_payments.html",
        {
            "request": request,
            "payments": payments,
            "project_id": project_id,
            "total": total,
            "paid": paid,
            "pending": pending,
            "overdue": overdue,
            "stats": stats,
            "user": get_user_context(current_user),
            "PaymentStatus": PaymentStatus,
        },
    )


@router.post("/project/{project_id}/add", response_class=HTMLResponse)
async def add_payment(
    request: Request,
    project_id: str,
    kind: str = Form(...),
    amount_eur: float = Form(...),
    due_date: str = Form(...),
    status: str = Form(PaymentStatus.PENDING.value),
    invoice_ref: Optional[str] = Form(None),
    db=Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Add a payment to a project."""
    stmt = select(Project).where(Project.project_id == project_id)
    result = await db.execute(stmt)
    project = result.scalars().first()

    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    try:
        status_enum = PaymentStatus(status)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid status")

    parsed_due = datetime.fromisoformat(due_date)

    payment = Payment(
        payment_id=str(uuid4()),
        project_id=project_id,
        kind=kind,
        amount_eur=amount_eur,
        due_date=parsed_due,
        status=status_enum,
        invoice_ref=invoice_ref,
    )

    db.add(payment)
    await db.commit()
    await db.refresh(payment)

    # Return updated payments list
    stmt = select(Payment).where(Payment.project_id == project_id).order_by(Payment.due_date)
    result = await db.execute(stmt)
    payments = result.scalars().all()

    total = sum(p.amount_eur for p in payments)
    paid = sum(p.amount_eur for p in payments if p.status == PaymentStatus.PAID)
    pending = sum(p.amount_eur for p in payments if p.status == PaymentStatus.PENDING)
    overdue = sum(p.amount_eur for p in payments if p.status == PaymentStatus.OVERDUE)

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
        "payments/_project_payments.html",
        {
            "request": request,
            "payments": payments,
            "project_id": project_id,
            "total": total,
            "paid": paid,
            "pending": pending,
            "overdue": overdue,
            "stats": stats,
            "user": get_user_context(current_user),
            "PaymentStatus": PaymentStatus,
        },
    )