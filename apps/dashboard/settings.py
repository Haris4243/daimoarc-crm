"""Settings page - configure all thresholds, caps, windows, weights, keyword lists."""
from fastapi import APIRouter, Request, Depends, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select, desc, func, and_
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Optional
from datetime import datetime
import json
from itertools import groupby

from apps.api.database import get_db
from apps.api.models import User, Settings, SystemEvent, Company, LeadTier
from apps.dashboard.auth import get_current_user, require_auth, get_user_context

router = APIRouter(prefix="/settings", tags=["settings"])
templates = Jinja2Templates(directory="apps/dashboard/templates")


# Default settings configuration with categories
DEFAULT_SETTINGS = {
    # Sending caps
    "daily_send_cap": {"type": "int", "default": "100", "label": "Daily Send Cap", "description": "Maximum emails per day", "category": "Sending Limits"},
    "hourly_send_cap": {"type": "int", "default": "20", "label": "Hourly Send Cap", "description": "Maximum emails per hour", "category": "Sending Limits"},

    # Bounce monitoring
    "bounce_threshold_pct": {"type": "float", "default": "5.0", "label": "Bounce Threshold (%)", "description": "Auto-pause trigger threshold", "category": "Bounce & Reply Monitoring"},
    "bounce_warning_pct": {"type": "float", "default": "2.0", "label": "Bounce Warning (%)", "description": "Monitor closely threshold", "category": "Bounce & Reply Monitoring"},

    # Reply rate monitoring
    "reply_rate_threshold_pct": {"type": "float", "default": "10.0", "label": "Reply Rate Threshold (%)", "description": "Alert if below this", "category": "Bounce & Reply Monitoring"},

    # Auto-pause
    "auto_pause_enabled": {"type": "bool", "default": "true", "label": "Auto-Pause Enabled", "description": "Automatically pause sending on high bounce/low reply", "category": "Auto-Pause"},
    "auto_pause_recovery_days": {"type": "int", "default": "7", "label": "Auto-Pause Recovery (days)", "description": "Days before attempting recovery", "category": "Auto-Pause"},

    # LLM Gateway
    "llm_provider_order": {"type": "json", "default": '["gemini", "groq", "openrouter", "ollama"]', "label": "LLM Provider Order", "description": "Fallback order (JSON array)", "category": "LLM Gateway"},
    "llm_shadow_mode": {"type": "bool", "default": "false", "label": "LLM Shadow Mode", "description": "Run new provider in shadow mode", "category": "LLM Gateway"},
    "llm_kill_switch": {"type": "bool", "default": "false", "label": "LLM Kill Switch", "description": "Disable all LLM calls", "category": "LLM Gateway"},

    # Validation windows
    "validation_cache_hours": {"type": "int", "default": "168", "label": "Validation Cache (hours)", "description": "How long to cache validation results", "category": "Validation"},
    "mx_check_timeout_sec": {"type": "int", "default": "5", "label": "MX Check Timeout (sec)", "description": "DNS MX lookup timeout", "category": "Validation"},

    # Scoring weights
    "score_weight_website": {"type": "float", "default": "0.3", "label": "Website Weight", "description": "Weight for website quality in lead score", "category": "Lead Scoring"},
    "score_weight_social": {"type": "float", "default": "0.2", "label": "Social Weight", "description": "Weight for social presence in lead score", "category": "Lead Scoring"},
    "score_weight_reviews": {"type": "float", "default": "0.2", "label": "Reviews Weight", "description": "Weight for reviews in lead score", "category": "Lead Scoring"},
    "score_weight_contact": {"type": "float", "default": "0.3", "label": "Contact Weight", "description": "Weight for contact completeness in lead score", "category": "Lead Scoring"},

    # Keywords
    "interested_keywords": {"type": "json", "default": '["interested", "quote", "pricing", "cost", "budget", "proposal", "meeting", "call", "demo", "schedule"]', "label": "Interested Keywords", "description": "Keywords that signal interest (JSON array)", "category": "Reply Classification"},
    "not_interested_keywords": {"type": "json", "default": '["not interested", "unsubscribe", "remove", "stop", "spam", "no thanks", "already have", "happy with current"]', "label": "Not Interested Keywords", "description": "Keywords that signal disinterest (JSON array)", "category": "Reply Classification"},
    "question_keywords": {"type": "json", "default": '["question", "how much", "what does", "can you", "do you", "pricing", "features", "compare"]', "label": "Question Keywords", "description": "Keywords that signal questions (JSON array)", "category": "Reply Classification"},

    # Email/Domain
    "sending_domain": {"type": "string", "default": "daimoarc.it", "label": "Sending Domain", "description": "Domain used for sending emails", "category": "Email Configuration"},
    "from_name": {"type": "string", "default": "DaimoArc Team", "label": "From Name", "description": "Display name for outgoing emails", "category": "Email Configuration"},
    "reply_to_email": {"type": "string", "default": "hello@daimoarc.it", "label": "Reply-To Email", "description": "Reply-to address for emails", "category": "Email Configuration"},

    # Notifications
    "telegram_enabled": {"type": "bool", "default": "false", "label": "Telegram Notifications", "description": "Enable Telegram bot notifications", "category": "Notifications"},
    "telegram_bot_token": {"type": "password", "default": "", "label": "Telegram Bot Token", "description": "Bot token from @BotFather", "category": "Notifications"},
    "telegram_chat_id": {"type": "string", "default": "", "label": "Telegram Chat ID", "description": "Chat ID for notifications", "category": "Notifications"},
    "email_alerts_enabled": {"type": "bool", "default": "false", "label": "Email Alerts", "description": "Send email alerts for critical events", "category": "Notifications"},
    "alert_email": {"type": "string", "default": "", "label": "Alert Email", "description": "Email address for critical alerts", "category": "Notifications"},

    # IMAP (for inbound processing)
    "imap_host": {"type": "string", "default": "", "label": "IMAP Host", "description": "IMAP server hostname", "category": "IMAP / Inbound"},
    "imap_port": {"type": "int", "default": "993", "label": "IMAP Port", "description": "IMAP server port", "category": "IMAP / Inbound"},
    "imap_user": {"type": "string", "default": "", "label": "IMAP Username", "description": "IMAP login username", "category": "IMAP / Inbound"},
    "imap_password": {"type": "password", "default": "", "label": "IMAP Password", "description": "IMAP login password", "category": "IMAP / Inbound"},

    # Base URLs (for link generation in emails, mockups, unsubscribe)
    "base_url": {"type": "string", "default": "http://localhost:8001", "label": "Base URL", "description": "Base URL for dashboard links (emails, unsubscribe)", "category": "Base URLs"},
    "mockup_base_url": {"type": "string", "default": "http://localhost:8002", "label": "Mockup Base URL", "description": "Base URL for mockup previews (/p/<slug>)", "category": "Base URLs"},

    # Scheduler
    "scheduler_enabled": {"type": "bool", "default": "true", "label": "Scheduler Enabled", "description": "Enable background job scheduler", "category": "Scheduler"},
    "enrichment_batch_size": {"type": "int", "default": "10", "label": "Enrichment Batch Size", "description": "Companies to enrich per batch", "category": "Scheduler"},
    "mockup_batch_size": {"type": "int", "default": "5", "label": "Mockup Batch Size", "description": "Mockups to generate per batch", "category": "Scheduler"},

    # Backup
    "backup_enabled": {"type": "bool", "default": "false", "label": "Auto Backup Enabled", "description": "Enable automatic database backups", "category": "Backup"},
    "backup_schedule": {"type": "string", "default": "0 2 * * *", "label": "Backup Schedule (cron)", "description": "Cron expression for backup schedule", "category": "Backup"},
    "backup_retention_days": {"type": "int", "default": "30", "label": "Backup Retention (days)", "description": "How long to keep backups", "category": "Backup"},
}


def get_settings_by_category():
    """Group settings by category for template rendering."""
    # Sort by category then by key
    sorted_items = sorted(DEFAULT_SETTINGS.items(), key=lambda x: (x[1]["category"], x[0]))
    grouped = {}
    for key, config in sorted_items:
        cat = config["category"]
        if cat not in grouped:
            grouped[cat] = []
        grouped[cat].append((key, config))
    return grouped


@router.get("", response_class=HTMLResponse)
async def settings_page(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Settings page with all configurable options."""
    # Load current settings from DB
    result = await db.execute(select(Settings))
    db_settings = {s.key: s.value for s in result.scalars().all()}

    # Merge with defaults
    settings_data = {}
    for key, config in DEFAULT_SETTINGS.items():
        value = db_settings.get(key, config["default"])
        settings_data[key] = {
            **config,
            "value": value,
        }

    # Group by category
    grouped_settings = get_settings_by_category()
    # Update with current values
    for cat, items in grouped_settings.items():
        grouped_settings[cat] = [(k, {**v, "value": settings_data[k]["value"]}) for k, v in items]

    # Get recent system events for audit log
    events_result = await db.execute(
        select(SystemEvent)
        .where(SystemEvent.event_type == "settings_changed")
        .order_by(desc(SystemEvent.created_at))
        .limit(20)
    )
    recent_changes = events_result.scalars().all()

    # Get stats for header (same pattern as dashboard_home)
    total_leads = await db.scalar(select(func.count(Company.company_id)).where(Company.is_deleted == False))
    tier_a = await db.scalar(select(func.count(Company.company_id)).where(and_(Company.tier == LeadTier.TIER_A, Company.is_deleted == False)))
    tier_b = await db.scalar(select(func.count(Company.company_id)).where(and_(Company.tier == LeadTier.TIER_B, Company.is_deleted == False)))

    stats = {
        "total_leads": total_leads or 0,
        "tier_a": tier_a or 0,
        "tier_b": tier_b or 0,
    }

    return templates.TemplateResponse(request, "settings/index.html", {
        "request": request,
        "stats": stats,
        "user": get_user_context(current_user),
        "grouped_settings": grouped_settings,
        "recent_changes": recent_changes})


@router.post("", response_class=HTMLResponse)
async def update_settings(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Update settings from form submission."""
    form = await request.form()

    changed = []
    for key, config in DEFAULT_SETTINGS.items():
        form_value = form.get(key)
        if form_value is None:
            # Check for checkbox (bool type) - unchecked means false
            if config["type"] == "bool":
                form_value = "false"
            else:
                continue

        # Type conversion
        try:
            if config["type"] == "int":
                form_value = str(int(form_value))
            elif config["type"] == "float":
                form_value = str(float(form_value))
            elif config["type"] == "bool":
                form_value = "true" if form_value.lower() in ("true", "on", "1", "yes") else "false"
            elif config["type"] == "json":
                # Validate JSON
                json.loads(form_value)
            # string and password pass through
        except (ValueError, json.JSONDecodeError) as e:
            return HTMLResponse(f"""
            <div class="p-4 bg-red-50 border border-red-200 rounded-lg">
                <p class="text-red-800">Invalid value for {config['label']}: {str(e)}</p>
            </div>
            """, status_code=400)

        # Get existing value
        existing = await db.scalar(select(Settings).where(Settings.key == key))
        old_value = existing.value if existing else config["default"]

        if form_value != old_value:
            if existing:
                existing.value = form_value
                existing.updated_at = datetime.utcnow()
            else:
                new_setting = Settings(key=key, value=form_value)
                db.add(new_setting)

            # Log the change
            event = SystemEvent(
                event_type="settings_changed",
                message=f"Setting '{key}' changed from '{old_value}' to '{form_value}' by {current_user.email}",
                context={"key": key, "old_value": old_value, "new_value": form_value, "user_id": str(current_user.user_id)},
            )
            db.add(event)
            changed.append({"key": key, "label": config["label"], "old": old_value, "new": form_value})

    if changed:
        await db.commit()

        # Return success with updated list
        changes_html = "".join([
            f'<li class="flex items-center gap-2"><span class="font-medium">{c["label"]}</span><span class="text-neutral-400">→</span><span class="font-mono text-green-600">{c["new"]}</span></li>'
            for c in changed
        ])
        return HTMLResponse(f"""
        <div class="p-4 bg-green-50 border border-green-200 rounded-lg">
            <p class="font-medium text-green-800 mb-2">Settings updated ({len(changed)} changed)</p>
            <ul class="text-sm text-neutral-700 space-y-1">{changes_html}</ul>
        </div>
        """)
    else:
        return HTMLResponse("""
        <div class="p-4 bg-yellow-50 border border-yellow-200 rounded-lg">
            <p class="text-yellow-800">No changes made</p>
        </div>
        """)


@router.post("/reset/{key}", response_class=HTMLResponse)
async def reset_setting(
    key: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Reset a single setting to default."""
    if key not in DEFAULT_SETTINGS:
        return HTMLResponse("Setting not found", status_code=404)

    config = DEFAULT_SETTINGS[key]
    default_value = config["default"]

    existing = await db.scalar(select(Settings).where(Settings.key == key))
    old_value = existing.value if existing else default_value

    if existing:
        existing.value = default_value
        existing.updated_at = datetime.utcnow()
    else:
        new_setting = Settings(key=key, value=default_value)
        db.add(new_setting)

    # Log the change
    event = SystemEvent(
        event_type="settings_changed",
        message=f"Setting '{key}' reset to default '{default_value}' by {current_user.email}",
        context={"key": key, "old_value": old_value, "new_value": default_value, "user_id": str(current_user.user_id), "action": "reset"},
    )
    db.add(event)

    await db.commit()

    return HTMLResponse(f"""
    <div class="p-4 bg-blue-50 border border-blue-200 rounded-lg">
        <p class="font-medium text-blue-800">{config['label']} reset to default</p>
        <p class="text-sm text-blue-700 mt-1">Default value: <code>{default_value}</code></p>
    </div>
    """)


@router.get("/audit", response_class=HTMLResponse)
async def settings_audit(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Settings audit log."""
    events_result = await db.execute(
        select(SystemEvent)
        .where(SystemEvent.event_type == "settings_changed")
        .order_by(desc(SystemEvent.created_at))
        .limit(100)
    )
    events = events_result.scalars().all()

    return templates.TemplateResponse(request, "settings/_audit_log.html", {
        "request": request,
        "events": events})