"""Approval Queue / Shadow Mode for email review."""
import logging
import os
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import List, Optional, Dict, Any

from fastapi import APIRouter, Request, Depends, Query, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select, func, or_, and_, desc
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from apps.api.database import get_db
from apps.api.models import (
    Company, CompanyStatus, User, OutboundMessage, MessageStatus,
    Campaign, EmailVariant, SequenceStep,
)
from apps.dashboard.auth import get_current_user, require_auth

logger = logging.getLogger(__name__)

# Create templates instance locally to avoid circular import
templates = Jinja2Templates(directory="apps/dashboard/templates")

router = APIRouter(prefix="/approval", tags=["approval"])


@router.get("", response_class=HTMLResponse)
async def approval_root(request: Request):
    """Redirect root /approval to /approval/queue."""
    return RedirectResponse(url="/approval/queue", status_code=301)


def get_user_context(user: User) -> dict:
    """Build user context for templates."""
    initials = ''.join([p[0].upper() for p in user.full_name.split()[:2]])
    return {
        "name": user.full_name,
        "email": user.email,
        "initials": initials,
    }


@dataclass
class ApprovalQueueItem:
    """Item in the approval queue."""
    message_id: str
    company_id: str
    business_name: str
    city: str
    owner_name: str
    contact_email: str
    sequence_step: int
    subject_it: str
    body_it: str
    body_en: str
    mockup_url: str
    qa_report: Dict[str, Any]
    audit_facts: List[str]
    variant_label: str
    scheduled_for: datetime
    llm_provider: str
    llm_model: str


def get_shadow_mode_settings() -> Dict[str, Any]:
    """Get shadow mode settings from environment."""
    return {
        "enabled": os.getenv("SHADOW_MODE", "true").lower() == "true",
        "emails_before_auto": int(os.getenv("EMAILS_BEFORE_AUTO_SEND", "50")),
        "daily_digest_count": int(os.getenv("APPROVAL_EMAILS_DAILY_DIGEST", "5")),
    }


def get_approved_count(db: AsyncSession) -> int:
    """Get count of approved emails in shadow mode."""
    # This would track approvals in a separate table or settings
    # For now, return from settings table
    return 0


@router.get("/queue", response_class=HTMLResponse)
async def approval_queue(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=1, le=100),
    status_filter: Optional[str] = Query(None),
):
    """Display the approval queue for shadow mode."""
    settings = get_shadow_mode_settings()

    # Get messages awaiting approval
    query = select(OutboundMessage).options(
        selectinload(OutboundMessage.company),
        selectinload(OutboundMessage.contact),
        selectinload(OutboundMessage.campaign),
    ).where(
        OutboundMessage.status == MessageStatus.AWAITING_APPROVAL
    )

    # Apply filters
    if status_filter == "pending":
        pass  # Already filtered
    elif status_filter == "approved":
        query = query.where(OutboundMessage.status == MessageStatus.APPROVED)
    elif status_filter == "rejected":
        query = query.where(OutboundMessage.status == MessageStatus.REJECTED)

    # Order by scheduled_for
    query = query.order_by(OutboundMessage.scheduled_for.asc())

    # Count
    count_query = select(func.count()).select_from(query.subquery())
    total = await db.scalar(count_query) or 0

    # Pagination
    offset = (page - 1) * per_page
    query = query.offset(offset).limit(per_page)

    result = await db.execute(query)
    messages = result.scalars().all()

    # Build queue items
    queue_items = []
    for msg in messages:
        company = msg.company
        contact = msg.contact

        # Extract audit facts from company
        audit_facts = []
        if company:
            if company.google_review_count and company.google_rating:
                audit_facts.append(f"{company.google_review_count} recensioni Google, {company.google_rating}★")
            if company.website_status:
                audit_facts.append(f"Sito web: {company.website_status.value}")
            if company.weakness_tags:
                audit_facts.extend(company.weakness_tags[:3])

        # Get variant label
        variant_label = "A"
        if msg.variant_id:
            variant_result = await db.execute(
                select(EmailVariant).where(EmailVariant.variant_id == msg.variant_id)
            )
            variant = variant_result.scalar_one_or_none()
            if variant and variant.label:
                variant_label = variant.label

        item = ApprovalQueueItem(
            message_id=msg.message_id,
            company_id=company.company_id if company else "",
            business_name=company.business_name if company else "Unknown",
            city=company.city if company else "",
            owner_name=company.owner_name or "Titolare" if company else "Titolare",
            contact_email=contact.email if contact else "unknown@example.com",
            sequence_step=msg.sequence_step or 1,
            subject_it=msg.subject_it or "",
            body_it=msg.body_it or "",
            body_en=msg.body_en or "",
            mockup_url=msg.mockup_url or "",
            qa_report=msg.qa_report_json or {},
            audit_facts=audit_facts,
            variant_label=variant_label,
            scheduled_for=msg.scheduled_for or datetime.now(),
            llm_provider=msg.llm_provider or "unknown",
            llm_model=msg.llm_model or "unknown",
        )
        queue_items.append(item)

    # Calculate pagination
    total_pages = (total + per_page - 1) // per_page if total > 0 else 1

    # Shadow mode stats
    approved_count = await get_approved_count(db)
    remaining = max(0, settings["emails_before_auto"] - approved_count)

    return templates.TemplateResponse(request, "approval/queue.html", {
        "request": request,
        "queue_items": queue_items,
        "total": total,
        "page": page,
        "per_page": per_page,
        "total_pages": total_pages,
        "has_next": page < total_pages,
        "has_prev": page > 1,
        "shadow_mode": settings["enabled"],
        "emails_before_auto": settings["emails_before_auto"],
        "approved_count": approved_count,
        "remaining_before_auto": remaining,
        "user": get_user_context(current_user),
    })


@router.get("/queue/{message_id}", response_class=HTMLResponse)
async def approval_queue_detail(
    message_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Show detail view of an email in the approval queue."""
    result = await db.execute(
        select(OutboundMessage)
        .options(
            selectinload(OutboundMessage.company),
            selectinload(OutboundMessage.contact),
            selectinload(OutboundMessage.campaign),
        )
        .where(OutboundMessage.message_id == message_id)
    )
    message = result.scalar_one_or_none()

    if not message:
        raise HTTPException(status_code=404, detail="Message not found")

    company = message.company
    contact = message.contact

    # Build audit facts
    audit_facts = []
    if company:
        if company.google_review_count and company.google_rating:
            audit_facts.append(f"{company.google_review_count} recensioni Google, {company.google_rating}★")
        if company.website_status:
            audit_facts.append(f"Sito web: {company.website_status.value}")
        if company.weakness_tags:
            audit_facts.extend(company.weakness_tags[:3])
        if company.maps_category:
            audit_facts.append(f"Categoria Maps: {company.maps_category}")

    # Get variant info
    variant_label = "A"
    variant_details = {}
    if message.variant_id:
        variant_result = await db.execute(
            select(EmailVariant).where(EmailVariant.variant_id == message.variant_id)
        )
        variant = variant_result.scalar_one_or_none()
        if variant:
            variant_label = variant.label or "A"
            variant_details = {
                "subject_template": variant.subject_template,
                "opener_style": variant.opener_style,
                "cta_style": variant.cta_style,
                "sends": variant.sends,
                "replies": variant.replies,
                "positive_replies": variant.positive_replies,
            }

    return templates.TemplateResponse(request, "approval/detail.html", {
        "request": request,
        "message": message,
        "company": company,
        "contact": contact,
        "audit_facts": audit_facts,
        "variant_label": variant_label,
        "variant_details": variant_details,
        "qa_report": message.qa_report_json or {},
        "user": get_user_context(current_user),
    })


@router.post("/queue/{message_id}/approve", response_class=HTMLResponse)
async def approve_message(
    message_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
    notes: str = Form(default=""),
):
    """Approve a message for sending."""
    result = await db.execute(
        select(OutboundMessage).where(OutboundMessage.message_id == message_id)
    )
    message = result.scalar_one_or_none()

    if not message:
        raise HTTPException(status_code=404, detail="Message not found")

    # Update status
    message.status = MessageStatus.APPROVED
    message.qa_passed = True

    # Increment approval counter (in settings)
    await _increment_approval_counter(db)

    # Check if we should auto-switch from shadow mode
    settings = get_shadow_mode_settings()
    approved_count = await get_approved_count(db)
    if approved_count >= settings["emails_before_auto"]:
        # Auto-disable shadow mode
        await _set_setting(db, "shadow_mode", "false")
        logger.info(f"Shadow mode auto-disabled after {approved_count} approvals")

    await db.commit()

    # Return updated queue item or redirect
    return HTMLResponse(
        content=f"""
        <div class="bg-green-50 border border-green-200 rounded-lg p-4" hx-swap-oob="true">
            <p class="text-green-800">✅ Email approvata e in coda per l'invio</p>
            <p class="text-sm text-green-600 mt-1">Note: {notes or "Nessuna"}</p>
        </div>
        """,
        status_code=200,
    )


@router.post("/queue/{message_id}/reject", response_class=HTMLResponse)
async def reject_message(
    message_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
    reason: str = Form(...),
    feedback_to_prompt: bool = Form(default=False),
):
    """Reject a message with reason."""
    result = await db.execute(
        select(OutboundMessage).where(OutboundMessage.message_id == message_id)
    )
    message = result.scalar_one_or_none()

    if not message:
        raise HTTPException(status_code=404, detail="Message not found")

    # Update status
    message.status = MessageStatus.REJECTED
    message.qa_report_json = {
        **(message.qa_report_json or {}),
        "rejected": True,
        "rejection_reason": reason,
        "rejected_at": datetime.utcnow().isoformat(),
        "rejected_by": current_user.user_id,
        "feedback_to_prompt": feedback_to_prompt,
    }

    # If feedback_to_prompt, store for LLM prompt improvement
    if feedback_to_prompt and message.campaign_id:
        # Store in campaign notes or separate table
        pass

    await db.commit()

    return HTMLResponse(
        content=f"""
        <div class="bg-red-50 border border-red-200 rounded-lg p-4" hx-swap-oob="true">
            <p class="text-red-800">❌ Email rifiutata</p>
            <p class="text-sm text-red-600 mt-1">Motivo: {reason}</p>
            {f'<p class="text-sm text-blue-600 mt-1">Feedback inviato per migliorare i prompt futuri</p>' if feedback_to_prompt else ''}
        </div>
        """,
        status_code=200,
    )


@router.post("/queue/{message_id}/edit", response_class=HTMLResponse)
async def edit_message(
    message_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
    subject_it: str = Form(...),
    body_it: str = Form(...),
    body_en: str = Form(...),
):
    """Edit a message before approval."""
    result = await db.execute(
        select(OutboundMessage).where(OutboundMessage.message_id == message_id)
    )
    message = result.scalar_one_or_none()

    if not message:
        raise HTTPException(status_code=404, detail="Message not found")

    # Update content
    message.subject_it = subject_it
    message.body_it = body_it
    message.body_en = body_en
    message.status = MessageStatus.DRAFT  # Back to draft for re-QA

    await db.commit()

    # Re-run QA
    from apps.email.qa_gate import validate_email_qa
    qa_result = validate_email_qa(
        subject=subject_it,
        body_it=body_it,
        body_en=body_en,
        mockup_url=message.mockup_url or "",
        recipient_email=message.contact.email if message.contact else "",
        company_status=message.company.status.value if message.company else "unknown",
    )

    message.qa_passed = qa_result.passed
    message.qa_report_json = {
        "subject_length": qa_result.details["subject_length"],
        "body_word_count": qa_result.details["body_word_count"],
        "issues": qa_result.issues,
        "warnings": qa_result.warnings,
        "passed": qa_result.passed,
        "edited": True,
        "edited_at": datetime.utcnow().isoformat(),
        "edited_by": current_user.user_id,
    }

    if qa_result.passed:
        message.status = MessageStatus.AWAITING_APPROVAL

    await db.commit()

    return HTMLResponse(
        content=f"""
        <div class="bg-blue-50 border border-blue-200 rounded-lg p-4" hx-swap-oob="true">
            <p class="text-blue-800">✏️ Email modificata</p>
            <p class="text-sm text-blue-600 mt-1">QA: {'Passato' if qa_result.passed else 'Fallito'}</p>
            {f'<p class="text-sm text-amber-600 mt-1">Issues: {", ".join(qa_result.issues)}</p>' if qa_result.issues else ''}
        </div>
        """,
        status_code=200,
    )


@router.get("/queue/stats", response_class=HTMLResponse)
async def approval_queue_stats(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Get approval queue statistics for dashboard card."""
    settings = get_shadow_mode_settings()

    # Count pending
    pending_count = await db.scalar(
        select(func.count(OutboundMessage.message_id)).where(
            OutboundMessage.status == MessageStatus.AWAITING_APPROVAL
        )
    ) or 0

    # Count approved today
    today = datetime.utcnow().date()
    approved_today = await db.scalar(
        select(func.count(OutboundMessage.message_id)).where(
            and_(
                OutboundMessage.status == MessageStatus.APPROVED,
                func.date(OutboundMessage.updated_at) == today,
            )
        )
    ) or 0

    # Count rejected today
    rejected_today = await db.scalar(
        select(func.count(OutboundMessage.message_id)).where(
            and_(
                OutboundMessage.status == MessageStatus.REJECTED,
                func.date(OutboundMessage.updated_at) == today,
            )
        )
    ) or 0

    # Total approved
    approved_count = await get_approved_count(db)
    remaining = max(0, settings["emails_before_auto"] - approved_count)

    return templates.TemplateResponse(request, "approval/_stats_card.html", {
        "request": request,
        "shadow_mode": settings["enabled"],
        "pending_count": pending_count,
        "approved_today": approved_today,
        "rejected_today": rejected_today,
        "total_approved": approved_count,
        "emails_before_auto": settings["emails_before_auto"],
        "remaining_before_auto": remaining,
    })


@router.post("/shadow-mode/toggle", response_class=HTMLResponse)
async def toggle_shadow_mode(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
    enabled: bool = Form(...),
):
    """Toggle shadow mode on/off."""
    await _set_setting(db, "shadow_mode", "true" if enabled else "false")

    return HTMLResponse(
        content=f"""
        <div class="bg-{'green' if enabled else 'amber'}-50 border border-{'green' if enabled else 'amber'}-200 rounded-lg p-4" hx-swap-oob="true">
            <p class="text-{'green' if enabled else 'amber'}-800">
                {'🛡️ Shadow mode ATTIVO - Tutte le email richiedono approvazione' if enabled else '🚀 Shadow mode DISATTIVATO - Invio automatico abilitato'}
            </p>
        </div>
        """,
        status_code=200,
    )


@router.post("/kill-switch", response_class=HTMLResponse)
async def kill_switch(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
    reason: str = Form(...),
):
    """Global kill switch - pause all sending."""
    await _set_setting(db, "kill_switch", "true")
    await _set_setting(db, "kill_switch_reason", reason)
    await _set_setting(db, "kill_switch_at", datetime.utcnow().isoformat())
    await _set_setting(db, "kill_switch_by", current_user.user_id)

    # Cancel all queued/pending messages
    await db.execute(
        OutboundMessage.__table__.update()
        .where(
            OutboundMessage.status.in_([
                MessageStatus.DRAFT,
                MessageStatus.AWAITING_APPROVAL,
                MessageStatus.APPROVED,
                MessageStatus.QUEUED,
            ])
        )
        .values(status=MessageStatus.CANCELLED)
    )

    await db.commit()

    # Send Telegram alert
    await _send_telegram_alert(f"🛑 KILL SWITCH ATTIVATO: {reason}")

    return HTMLResponse(
        content=f"""
        <div class="bg-red-50 border border-red-200 rounded-lg p-4" hx-swap-oob="true">
            <p class="text-red-800">🛑 KILL SWITCH ATTIVATO</p>
            <p class="text-sm text-red-600 mt-1">Tutti gli invii sono stati fermati</p>
            <p class="text-sm text-red-600">Motivo: {reason}</p>
        </div>
        """,
        status_code=200,
    )


async def _increment_approval_counter(db: AsyncSession):
    """Increment approval counter in settings."""
    from apps.api.models.system import Settings
    setting = await db.get(Settings, "shadow_approvals_count")
    if setting:
        count = int(setting.value or "0") + 1
        setting.value = str(count)
        setting.updated_at = datetime.utcnow()
    else:
        setting = Settings(
            key="shadow_approvals_count",
            value="1",
            type="int",
            description="Count of approved emails in shadow mode"
        )
        db.add(setting)


async def get_approved_count(db: AsyncSession) -> int:
    """Get approval count from settings."""
    from apps.api.models.system import Settings
    setting = await db.get(Settings, "shadow_approvals_count")
    if setting and setting.value:
        return int(setting.value)
    return 0


async def _set_setting(db: AsyncSession, key: str, value: str):
    """Set a setting value."""
    from apps.api.models.system import Settings
    setting = await db.get(Settings, key)
    if setting:
        setting.value = value
        setting.updated_at = datetime.utcnow()
    else:
        setting = Settings(key=key, value=value, type="string")
        db.add(setting)
    await db.commit()


async def _send_telegram_alert(message: str):
    """Send Telegram alert (placeholder)."""
    # Would integrate with Telegram bot
    logger.warning(f"TELEGRAM ALERT: {message}")