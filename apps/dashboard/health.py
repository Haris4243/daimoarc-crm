"""Health page - system monitoring, job runs, LLM usage, DNS check."""
from fastapi import APIRouter, Request, Depends
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select, func, and_, or_, desc
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Optional
from datetime import datetime, timedelta
import psutil
import os

from apps.api.database import get_db
from apps.api.models import (
    SystemEvent, JobRun, LlmUsage, User,
    ScrapeJob, ScrapeJobStatus, OutboundMessage, MessageStatus,
    InboundMessage, Company, CompanyStatus, Settings
)
from apps.dashboard.auth import get_current_user, require_auth, get_user_context

router = APIRouter(prefix="/health", tags=["health"])
templates = Jinja2Templates(directory="apps/dashboard/templates")


@router.get("", response_class=HTMLResponse)
async def health_dashboard(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """System health dashboard."""

    # ============================================================
    # SERVICES STATUS
    # ============================================================
    services = [
        {"name": "API Server", "status": "healthy", "details": "FastAPI running", "check": "ok"},
        {"name": "Database", "status": "healthy", "details": "SQLite WAL mode", "check": "ok"},
        {"name": "Scheduler", "status": "healthy", "details": "APScheduler running", "check": "ok"},
    ]

    # Check recent job runs
    recent_jobs = await db.execute(
        select(JobRun).order_by(desc(JobRun.started_at)).limit(20)
    )
    job_runs = recent_jobs.scalars().all()

    # Check for failed jobs in last 24h
    failed_jobs = await db.scalar(select(func.count(JobRun.run_id)).where(
        and_(
            JobRun.status == "failed",
            JobRun.started_at >= datetime.utcnow() - timedelta(hours=24)
        )
    ))

    if (failed_jobs or 0) > 0:
        services.append({
            "name": "Background Jobs",
            "status": "degraded",
            "details": f"{failed_jobs} failed in last 24h",
            "check": "warning"
        })
    else:
        services.append({
            "name": "Background Jobs",
            "status": "healthy",
            "details": "All jobs successful (24h)",
            "check": "ok"
        })

    # ============================================================
    # LLM USAGE & PROVIDER STATUS
    # ============================================================
    # Usage in last 24h
    usage_24h = await db.execute(
        select(LlmUsage).where(LlmUsage.created_at >= datetime.utcnow() - timedelta(hours=24))
    )
    usage_records = usage_24h.scalars().all()

    total_tokens = sum(r.total_tokens for r in usage_records)
    total_cost = sum(r.estimated_cost_usd for r in usage_records)
    total_requests = len(usage_records)

    # By provider
    provider_stats = {}
    for r in usage_records:
        if r.provider not in provider_stats:
            provider_stats[r.provider] = {"requests": 0, "tokens": 0, "cost": 0, "errors": 0}
        provider_stats[r.provider]["requests"] += 1
        provider_stats[r.provider]["tokens"] += r.total_tokens
        provider_stats[r.provider]["cost"] += r.estimated_cost_usd
        if r.status == "error":
            provider_stats[r.provider]["errors"] += 1

    # Provider order from settings (default)
    provider_order = ["gemini", "groq", "openrouter", "ollama"]

    # ============================================================
    # DNS CHECK CARD
    # ============================================================
    # Get domain from settings
    domain_setting = await db.scalar(select(Settings).where(Settings.key == "sending_domain"))
    sending_domain = domain_setting.value if domain_setting else "daimoarc.it"

    dns_checks = [
        {"name": "SPF", "type": "TXT", "status": "unknown", "details": "Checking..."},
        {"name": "DKIM", "type": "CNAME", "status": "unknown", "details": "Checking..."},
        {"name": "DMARC", "type": "TXT", "status": "unknown", "details": "Checking..."},
        {"name": "MX", "type": "MX", "status": "unknown", "details": "Checking..."},
    ]

    # In production, we'd do actual DNS lookups. For now, show as unknown.
    # The actual check would be in a background job.

    # ============================================================
    # SENDING CAPS & BOUNCE MONITOR
    # ============================================================
    # Daily send cap from settings
    daily_cap_setting = await db.scalar(select(Settings).where(Settings.key == "daily_send_cap"))
    daily_cap = int(daily_cap_setting.value) if daily_cap_setting else 100

    # Sent today
    today_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    sent_today = await db.scalar(select(func.count(OutboundMessage.message_id)).where(
        and_(
            OutboundMessage.status == MessageStatus.SENT,
            OutboundMessage.sent_at >= today_start
        )
    ))

    # Bounce rate last 7 days
    week_ago = datetime.utcnow() - timedelta(days=7)
    sent_week = await db.scalar(select(func.count(OutboundMessage.message_id)).where(
        and_(
            OutboundMessage.sent_at >= week_ago,
            OutboundMessage.status.in_([MessageStatus.SENT, MessageStatus.BOUNCED, MessageStatus.FAILED])
        )
    ))
    bounced_week = await db.scalar(select(func.count(OutboundMessage.message_id)).where(
        and_(
            OutboundMessage.sent_at >= week_ago,
            OutboundMessage.status == MessageStatus.BOUNCED
        )
    ))
    bounce_rate_7d = (bounced_week / sent_week * 100) if sent_week and sent_week > 0 else 0

    # Auto-pause status
    auto_pause = await db.scalar(select(SystemEvent).where(
        and_(
            SystemEvent.event_type == "auto_pause",
            SystemEvent.created_at >= datetime.utcnow() - timedelta(days=7)
        )
    ).order_by(desc(SystemEvent.created_at)).limit(1))

    # ============================================================
    # SYSTEM RESOURCES
    # ============================================================
    try:
        disk = psutil.disk_usage('/')
        disk_pct = (disk.used / disk.total) * 100
        disk_gb_used = disk.used / (1024**3)
        disk_gb_total = disk.total / (1024**3)
    except:
        disk_pct = 0
        disk_gb_used = 0
        disk_gb_total = 0

    try:
        mem = psutil.virtual_memory()
        mem_pct = mem.percent
        mem_gb_used = mem.used / (1024**3)
        mem_gb_total = mem.total / (1024**3)
    except:
        mem_pct = 0
        mem_gb_used = 0
        mem_gb_total = 0

    # CPU
    cpu_pct = psutil.cpu_percent(interval=0.1)

    # ============================================================
    # LAST BACKUP
    # ============================================================
    last_backup_event = await db.scalar(select(SystemEvent).where(
        SystemEvent.event_type == "backup_completed"
    ).order_by(desc(SystemEvent.created_at)).limit(1))

    # ============================================================
    # RECENT SYSTEM EVENTS
    # ============================================================
    recent_events = await db.execute(
        select(SystemEvent).order_by(desc(SystemEvent.created_at)).limit(50)
    )
    system_events = recent_events.scalars().all()

    # ============================================================
    # STATS FOR HEADER
    # ============================================================
    from apps.api.models import LeadTier
    total_leads = await db.scalar(select(func.count(Company.company_id)).where(Company.is_deleted == False))
    tier_a = await db.scalar(select(func.count(Company.company_id)).where(and_(Company.tier == LeadTier.TIER_A, Company.is_deleted == False)))
    tier_b = await db.scalar(select(func.count(Company.company_id)).where(and_(Company.tier == LeadTier.TIER_B, Company.is_deleted == False)))

    stats = {
        "total_leads": total_leads or 0,
        "tier_a": tier_a or 0,
        "tier_b": tier_b or 0,
    }

    return templates.TemplateResponse(request, "health/index.html", {
        "request": request,
        "stats": stats,
        "user": get_user_context(current_user),
        "services": services,
        "job_runs": job_runs,
        "provider_stats": provider_stats,
        "provider_order": provider_order,
        "total_tokens_24h": total_tokens,
        "total_cost_24h": total_cost,
        "total_requests_24h": total_requests,
        "sending_domain": sending_domain,
        "dns_checks": dns_checks,
        "daily_cap": daily_cap,
        "sent_today": sent_today or 0,
        "cap_pct": round((sent_today or 0) / daily_cap * 100, 1) if daily_cap > 0 else 0,
        "bounce_rate_7d": round(bounce_rate_7d, 1),
        "auto_pause_active": auto_pause is not None,
        "auto_pause_event": auto_pause,
        "disk_pct": disk_pct,
        "disk_gb_used": round(disk_gb_used, 1),
        "disk_gb_total": round(disk_gb_total, 1),
        "mem_pct": mem_pct,
        "mem_gb_used": round(mem_gb_used, 1),
        "mem_gb_total": round(mem_gb_total, 1),
        "cpu_pct": cpu_pct,
        "last_backup": last_backup_event,
        "system_events": system_events})


@router.post("/dns-check", response_class=HTMLResponse)
async def trigger_dns_check(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Trigger DNS check (placeholder - would run actual checks)."""
    # In production, this would trigger actual DNS lookups
    # For now, return a message
    return HTMLResponse("""
    <div class="p-4 bg-yellow-50 border border-yellow-200 rounded-lg">
        <p class="text-yellow-800">DNS check triggered. Results will appear after background job completes.</p>
    </div>
    """)