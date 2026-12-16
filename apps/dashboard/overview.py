"""Overview dashboard enhancement - funnel, pipeline, revenue, alerts."""
from fastapi import APIRouter, Request, Depends
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select, func, and_, or_, case
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from typing import Optional
from datetime import datetime, timedelta

from apps.api.database import get_db
from apps.api.models import (
    Company, CompanyStatus, Deal, DealStage, Project, ProjectStatus,
    Payment, PaymentStatus, Retainer, RetainerStatus, Task, TaskStatus,
    ScrapeJob, ScrapeJobStatus, OutboundMessage, MessageStatus,
    InboundMessage, Classification, User, Activity, SystemEvent
)
from apps.dashboard.auth import get_current_user, require_auth, get_user_context

router = APIRouter(prefix="/overview", tags=["overview"])
templates = Jinja2Templates(directory="apps/dashboard/templates")


@router.get("", response_class=HTMLResponse)
async def overview_dashboard(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Enhanced overview dashboard with funnel, pipeline, revenue, alerts."""

    # ============================================================
    # FUNNEL STATS
    # ============================================================
    # Scraped
    scraped = await db.scalar(select(func.count(Company.company_id)).where(Company.is_deleted == False))

    # Qualified (enriched + validated)
    enriched = await db.scalar(select(func.count(Company.company_id)).where(
        and_(Company.status == CompanyStatus.ENRICHED, Company.is_deleted == False)
    ))
    validated = await db.scalar(select(func.count(Company.company_id)).where(
        and_(Company.status == CompanyStatus.VALIDATED, Company.is_deleted == False)
    ))
    qualified = (enriched or 0) + (validated or 0)

    # Contacted (queued + contacted)
    queued = await db.scalar(select(func.count(Company.company_id)).where(
        and_(Company.status == CompanyStatus.QUEUED, Company.is_deleted == False)
    ))
    contacted = await db.scalar(select(func.count(Company.company_id)).where(
        and_(Company.status == CompanyStatus.CONTACTED, Company.is_deleted == False)
    ))
    contacted_count = (queued or 0) + (contacted or 0)

    # Replied
    replied = await db.scalar(select(func.count(Company.company_id)).where(
        and_(Company.status == CompanyStatus.REPLIED, Company.is_deleted == False)
    ))

    # Interested
    interested = await db.scalar(select(func.count(Company.company_id)).where(
        and_(Company.status == CompanyStatus.INTERESTED, Company.is_deleted == False)
    ))

    # Call scheduled (from deals) - DB uses 'deal_id' as PK
    call_scheduled = await db.scalar(select(func.count(Deal.deal_id)).where(
        Deal.stage == DealStage.CALL_SCHEDULED
    ))

    # Proposal sent
    proposal_sent = await db.scalar(select(func.count(Deal.deal_id)).where(
        Deal.stage == DealStage.PROPOSAL_SENT
    ))

    # Won
    won = await db.scalar(select(func.count(Deal.deal_id)).where(
        Deal.stage == DealStage.WON
    ))

    funnel = {
        "scraped": scraped or 0,
        "qualified": qualified,
        "contacted": contacted_count,
        "replied": replied or 0,
        "interested": interested or 0,
        "call_scheduled": call_scheduled or 0,
        "proposal_sent": proposal_sent or 0,
        "won": won or 0,
    }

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

    total_bounced = await db.scalar(select(func.count(OutboundMessage.message_id)).where(
        and_(
            OutboundMessage.status == MessageStatus.BOUNCED,
            OutboundMessage.sent_at >= thirty_days_ago
        )
    ))

    reply_rate = (total_replied / total_sent * 100) if total_sent and total_sent > 0 else 0
    bounce_rate = (total_bounced / total_sent * 100) if total_sent and total_sent > 0 else 0

    email_metrics = {
        "sent_30d": total_sent or 0,
        "replied_30d": total_replied or 0,
        "bounced_30d": total_bounced or 0,
        "reply_rate": round(reply_rate, 1),
        "bounce_rate": round(bounce_rate, 1),
    }

    # ============================================================
    # PIPELINE VALUE
    # ============================================================
    pipeline_stages = ["interested", "call_scheduled", "proposal_sent", "won", "lost"]
    pipeline_value = {}
    pipeline_counts = {}

    for stage in pipeline_stages:
        value = await db.scalar(select(func.sum(Deal.value_eur)).where(Deal.stage == DealStage(stage)))
        count = await db.scalar(select(func.count(Deal.deal_id)).where(Deal.stage == DealStage(stage)))
        pipeline_value[stage] = value or 0
        pipeline_counts[stage] = count or 0

    total_pipeline = sum(pipeline_value.values())

    # ============================================================
    # REVENUE
    # ============================================================
    # This month revenue
    this_month_start = datetime.utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    revenue_this_month = await db.scalar(select(func.sum(Payment.amount_eur)).where(
        and_(
            Payment.status == PaymentStatus.PAID,
            Payment.paid_at >= this_month_start
        )
    ))

    # Last month revenue for comparison
    last_month_start = (this_month_start - timedelta(days=1)).replace(day=1)
    revenue_last_month = await db.scalar(select(func.sum(Payment.amount_eur)).where(
        and_(
            Payment.status == PaymentStatus.PAID,
            Payment.paid_at >= last_month_start,
            Payment.paid_at < this_month_start
        )
    ))

    # MRR from active retainers
    mrr = await db.scalar(select(func.sum(Retainer.monthly_amount_eur)).where(
        Retainer.status == RetainerStatus.ACTIVE
    ))

    revenue = {
        "this_month": revenue_this_month or 0,
        "last_month": revenue_last_month or 0,
        "mrr": mrr or 0,
        "growth_pct": round(((revenue_this_month or 0) - (revenue_last_month or 0)) / (revenue_last_month or 1) * 100, 1) if revenue_last_month else 0,
    }

    # ============================================================
    # ALERTS
    # ============================================================
    alerts = []

    # High bounce rate
    if bounce_rate > 5:
        alerts.append({
            "type": "warning",
            "icon": "exclamation-triangle",
            "title": "High Bounce Rate",
            "message": f"Bounce rate is {bounce_rate:.1f}% (threshold: 5%)",
            "action_url": "/health",
            "action_label": "View Health"
        })

    # Queue waiting (emails pending approval)
    pending_approval = await db.scalar(select(func.count(OutboundMessage.message_id)).where(
        OutboundMessage.status == MessageStatus.AWAITING_APPROVAL
    ))
    if (pending_approval or 0) > 10:
        alerts.append({
            "type": "info",
            "icon": "clock",
            "title": "Emails Awaiting Approval",
            "message": f"{pending_approval} emails waiting for approval",
            "action_url": "/approval",
            "action_label": "Review"
        })

    # Overdue payments
    overdue_payments = await db.scalar(select(func.count(Payment.payment_id)).where(
        and_(
            Payment.status == PaymentStatus.OVERDUE,
            Payment.due_date < datetime.utcnow()
        )
    ))
    if (overdue_payments or 0) > 0:
        alerts.append({
            "type": "danger",
            "icon": "exclamation-circle",
            "title": "Overdue Payments",
            "message": f"{overdue_payments} payments overdue",
            "action_url": "/payments?status=overdue",
            "action_label": "View"
        })

    # Overdue tasks
    overdue_tasks = await db.scalar(select(func.count(Task.task_id)).where(
        and_(
            Task.due_at < datetime.utcnow(),
            Task.status.in_([TaskStatus.PENDING, TaskStatus.IN_PROGRESS])
        )
    ))
    if (overdue_tasks or 0) > 0:
        alerts.append({
            "type": "danger",
            "icon": "exclamation-circle",
            "title": "Overdue Tasks",
            "message": f"{overdue_tasks} tasks overdue",
            "action_url": "/tasks?overdue_only=true",
            "action_label": "View"
        })

    # Retainer renewals due in 14 days
    renewal_cutoff = datetime.utcnow() + timedelta(days=14)
    upcoming_renewals = await db.scalar(select(func.count(Retainer.retainer_id)).where(
        and_(
            Retainer.status == RetainerStatus.ACTIVE,
            Retainer.next_charge_date <= renewal_cutoff,
            Retainer.next_charge_date >= datetime.utcnow()
        )
    ))
    if (upcoming_renewals or 0) > 0:
        alerts.append({
            "type": "warning",
            "icon": "calendar",
            "title": "Upcoming Retainer Renewals",
            "message": f"{upcoming_renewals} renewals due in 14 days",
            "action_url": "/retainers",
            "action_label": "View"
        })

    # Auto-pause check (high bounce + low reply)
    auto_pause_events = await db.execute(select(SystemEvent).where(
        and_(
            SystemEvent.event_type == "auto_pause",
            SystemEvent.created_at >= datetime.utcnow() - timedelta(days=7)
        )
    ).order_by(SystemEvent.created_at.desc()).limit(1))
    if auto_pause_events.scalar_one_or_none():
        alerts.append({
            "type": "danger",
            "icon": "pause-circle",
            "title": "Auto-Pause Active",
            "message": "Sending paused due to high bounce/low reply rate",
            "action_url": "/settings",
            "action_label": "Review Settings"
        })

    # Scraping jobs stuck
    stuck_jobs = await db.scalar(select(func.count(ScrapeJob.job_id)).where(
        and_(
            ScrapeJob._status == ScrapeJobStatus.RUNNING.value,
            ScrapeJob.started_at < datetime.utcnow() - timedelta(hours=2)
        )
    ))
    if (stuck_jobs or 0) > 0:
        alerts.append({
            "type": "warning",
            "icon": "exclamation-triangle",
            "title": "Stuck Scraping Jobs",
            "message": f"{stuck_jobs} scraping jobs running for >2 hours",
            "action_url": "/scraping",
            "action_label": "Check"
        })

    # ============================================================
    # QUICK ACTIONS
    # ============================================================
    # Tasks due today
    today_end = datetime.utcnow().replace(hour=23, minute=59, second=59)
    tasks_today = await db.scalar(select(func.count(Task.task_id)).where(
        and_(
            Task.due_at <= today_end,
            Task.due_at >= datetime.utcnow().replace(hour=0, minute=0, second=0),
            Task.status.in_([TaskStatus.PENDING, TaskStatus.IN_PROGRESS])
        )
    ))

    # Active projects
    active_projects = await db.scalar(select(func.count(Project.project_id)).where(
        Project.status.in_([ProjectStatus.ONBOARDING, ProjectStatus.IN_DELIVERY, ProjectStatus.REVIEW])
    ))

    # Pending deals
    pending_deals = pipeline_counts.get("interested", 0) + pipeline_counts.get("call_scheduled", 0)

    quick_stats = {
        "tasks_today": tasks_today or 0,
        "overdue_tasks": overdue_tasks or 0,
        "active_projects": active_projects or 0,
        "pending_deals": pending_deals,
        "total_pipeline_value": total_pipeline,
    }

    stats = {
        "total_leads": 0,
        "tier_a": 0,
        "tier_b": 0,
    }
    return templates.TemplateResponse(request, "overview/index.html", {
        "user": get_user_context(current_user),
        "stats": stats,
        "funnel": funnel,
        "email_metrics": email_metrics,
        "pipeline_value": pipeline_value,
        "pipeline_counts": pipeline_counts,
        "revenue": revenue,
        "alerts": alerts,
        "quick_stats": quick_stats,
        "overdue_payments": overdue_payments or 0,
        "upcoming_renewals": upcoming_renewals or 0,
        "pending_approval": pending_approval or 0})


@router.get("/stats-cards", response_class=HTMLResponse)
async def overview_stats_cards(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """HTMX partial for stats cards (for live refresh)."""
    # Reuse the same logic but return partial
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

    total_bounced = await db.scalar(select(func.count(OutboundMessage.message_id)).where(
        and_(
            OutboundMessage.status == MessageStatus.BOUNCED,
            OutboundMessage.sent_at >= thirty_days_ago
        )
    ))

    reply_rate = (total_replied / total_sent * 100) if total_sent and total_sent > 0 else 0
    bounce_rate = (total_bounced / total_sent * 100) if total_sent and total_sent > 0 else 0

    pipeline_stages = ["interested", "call_scheduled", "proposal_sent", "won", "lost"]
    pipeline_value = {}
    for stage in pipeline_stages:
        value = await db.scalar(select(func.sum(Deal.value_eur)).where(Deal.stage == DealStage(stage)))
        pipeline_value[stage] = value or 0

    this_month_start = datetime.utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    revenue_this_month = await db.scalar(select(func.sum(Payment.amount_eur)).where(
        and_(
            Payment.status == PaymentStatus.PAID,
            Payment.paid_at >= this_month_start
        )
    ))

    mrr = await db.scalar(select(func.sum(Retainer.monthly_amount_eur)).where(
        Retainer.status == RetainerStatus.ACTIVE
    ))

    overdue_tasks = await db.scalar(select(func.count(Task.task_id)).where(
        and_(
            Task.due_at < datetime.utcnow(),
            Task.status.in_([TaskStatus.PENDING, TaskStatus.IN_PROGRESS])
        )
    ))

    return templates.TemplateResponse(request, "overview/_stats_cards.html", {
        "total_sent": total_sent or 0,
        "total_replied": total_replied or 0,
        "reply_rate": round(reply_rate, 1),
        "bounce_rate": round(bounce_rate, 1),
        "pipeline_value": pipeline_value,
        "total_pipeline": sum(pipeline_value.values()),
        "revenue_this_month": revenue_this_month or 0,
        "mrr": mrr or 0,
        "overdue_tasks": overdue_tasks or 0})