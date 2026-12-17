"""CRM page - comprehensive overview of deals, projects, payments, retainers, tasks."""
from fastapi import APIRouter, Request, Depends, Query
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select, func, and_, case
from sqlalchemy.ext.asyncio import AsyncSession
from datetime import datetime, timedelta
from typing import Optional, List

from apps.api.database import get_db
from apps.api.models import (
    User, Company, Deal, DealStage, Project, ProjectStatus,
    Payment, PaymentStatus, Retainer, RetainerStatus, Task, TaskStatus,
    OutboundMessage, MessageStatus, InboundMessage, CompanyStatus,
    LeadTier
)
from apps.dashboard.auth import require_auth, get_user_context

router = APIRouter(prefix="/crm", tags=["crm"])
templates = Jinja2Templates(directory="apps/dashboard/templates")


@router.get("", response_class=HTMLResponse)
async def crm_page(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """CRM overview page with aggregated statistics and navigation."""

    # ============================================================
    # LEAD COUNTS
    # ============================================================
    total_leads = await db.scalar(select(func.count(Company.company_id)).where(Company.is_deleted == False))
    tier_a = await db.scalar(select(func.count(Company.company_id)).where(
        and_(Company.tier == LeadTier.TIER_A, Company.is_deleted == False)
    ))
    tier_b = await db.scalar(select(func.count(Company.company_id)).where(
        and_(Company.tier == LeadTier.TIER_B, Company.is_deleted == False)
    ))

    # ============================================================
    # DEAL STATS
    # ============================================================
    total_deals = await db.scalar(select(func.count(Deal.deal_id)))

    # Deals by stage
    deals_by_stage = {}
    for stage in ["interested", "call_scheduled", "proposal_sent", "won", "lost"]:
        count = await db.scalar(select(func.count(Deal.deal_id)).where(
            Deal.stage == DealStage(stage)
        ))
        value = await db.scalar(select(func.sum(Deal.value_eur)).where(
            Deal.stage == DealStage(stage)
        ))
        deals_by_stage[stage] = {
            "count": count or 0,
            "value": value or 0
        }

    total_pipeline_value = sum(d["value"] for d in deals_by_stage.values())

    # ============================================================
    # PROJECT STATS
    # ============================================================
    total_projects = await db.scalar(select(func.count(Project.project_id)))

    # Projects by status
    projects_by_status = {}
    for status in ["onboarding", "in_delivery", "review", "live", "on_hold", "cancelled"]:
        count = await db.scalar(select(func.count(Project.project_id)).where(
            Project.status == ProjectStatus(status)
        ))
        projects_by_status[status] = count or 0

    # Active projects
    active_projects = projects_by_status.get("onboarding", 0) + \
                      projects_by_status.get("in_delivery", 0) + \
                      projects_by_status.get("review", 0)

    # ============================================================
    # PAYMENT STATS
    # ============================================================
    total_payments = await db.scalar(select(func.count(Payment.payment_id)))

    # Payments by status
    pending_payments = await db.scalar(select(func.count(Payment.payment_id)).where(
        Payment.status == PaymentStatus.PENDING
    ))

    paid_payments = await db.scalar(select(func.sum(Payment.amount_eur)).where(
        Payment.status == PaymentStatus.PAID
    ))

    overdue_payments = await db.scalar(select(func.count(Payment.payment_id)).where(
        and_(
            Payment.status == PaymentStatus.OVERDUE,
            Payment.due_date < datetime.utcnow()
        )
    ))
    overdue_amount = await db.scalar(select(func.sum(Payment.amount_eur)).where(
        and_(
            Payment.status == PaymentStatus.OVERDUE,
            Payment.due_date < datetime.utcnow()
        )
    ))

    # ============================================================
    # RETAINER STATS
    # ============================================================
    total_retainers = await db.scalar(select(func.count(Retainer.retainer_id)))

    active_retainers = await db.scalar(select(func.count(Retainer.retainer_id)).where(
        Retainer.status == RetainerStatus.ACTIVE
    ))

    paused_retainers = await db.scalar(select(func.count(Retainer.retainer_id)).where(
        Retainer.status == RetainerStatus.PAUSED
    ))

    # MRR and ARR
    mrr = await db.scalar(select(func.sum(Retainer.monthly_amount_eur)).where(
        Retainer.status == RetainerStatus.ACTIVE
    )) or 0
    arr = mrr * 12

    # ============================================================
    # TASK STATS
    # ============================================================
    total_tasks = await db.scalar(select(func.count(Task.task_id)).where(Task.is_deleted == False))

    pending_tasks = await db.scalar(select(func.count(Task.task_id)).where(
        and_(Task.status == TaskStatus.PENDING, Task.is_deleted == False)
    ))

    overdue_tasks = await db.scalar(select(func.count(Task.task_id)).where(
        and_(
            Task.due_at < datetime.utcnow(),
            Task.status.in_([TaskStatus.PENDING, TaskStatus.IN_PROGRESS]),
            Task.is_deleted == False
        )
    ))

    # ============================================================
    # EMAIL METRICS (last 30 days)
    # ============================================================
    thirty_days_ago = datetime.utcnow() - timedelta(days=30)

    total_sent = await db.scalar(select(func.count(OutboundMessage.message_id)).where(
        and_(
            OutboundMessage.status == MessageStatus.SENT,
            OutboundMessage.sent_at >= thirty_days_ago
        )
    ))

    total_replied = await db.scalar(select(func.count(InboundMessage.inbound_id)).where(
        InboundMessage.received_at >= thirty_days_ago
    ))

    reply_rate = (total_replied / total_sent * 100) if total_sent else 0

    # ============================================================
    # COMPANY STATUS (from deals flow)
    # ============================================================
    won_count = await db.scalar(select(func.count(Company.company_id)).where(
        and_(Company.status == CompanyStatus.WON, Company.is_deleted == False)
    ))

    # ============================================================
    # BUILD CONTEXT
    # ============================================================
    stats = {
        "total_leads": total_leads or 0,
        "tier_a": tier_a or 0,
        "tier_b": tier_b or 0,
        "total_deals": total_deals or 0,
        "total_projects": total_projects or 0,
        "total_payments": total_payments or 0,
        "total_retainers": total_retainers or 0,
        "total_tasks": total_tasks or 0,
        "pipeline_value": total_pipeline_value,
        "mrr": mrr or 0,
        "arr": arr or 0,
        "won_companies": won_count or 0,
    }

    email_metrics = {
        "sent_30d": total_sent or 0,
        "replied_30d": total_replied or 0,
        "reply_rate": round(reply_rate, 1),
    }

    payment_summary = {
        "pending_count": pending_payments or 0,
        "paid_amount": paid_payments or 0,
        "overdue_count": overdue_payments or 0,
        "overdue_amount": overdue_amount or 0,
    }

    task_summary = {
        "pending": pending_tasks or 0,
        "overdue": overdue_tasks or 0,
    }

    retainer_summary = {
        "total": total_retainers or 0,
        "active": active_retainers or 0,
        "paused": paused_retainers or 0,
        "mrr": mrr or 0,
    }

    return templates.TemplateResponse(request, "crm/index.html", {
        "request": request,
        "user": get_user_context(current_user),
        "stats": stats,
        "deals_by_stage": deals_by_stage,
        "projects_by_status": projects_by_status,
        "email_metrics": email_metrics,
        "payment_summary": payment_summary,
        "task_summary": task_summary,
        "retainer_summary": retainer_summary,
        "active_projects": active_projects or 0,
    })