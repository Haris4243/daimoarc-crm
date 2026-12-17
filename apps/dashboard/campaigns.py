"""Campaign management for the DaimoArc dashboard."""
from datetime import datetime, timedelta
from typing import Optional
from uuid import uuid4

from fastapi import APIRouter, Request, Depends, Query, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select, func, and_, desc
from sqlalchemy.orm import selectinload
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.database import get_db
from apps.api.models import (
    User,
    Company,
    Campaign,
    SequenceStep,
    EmailVariant,
    OutboundMessage,
    LeadTier,
)
from apps.api.models.crm import Deal, Project
from apps.api.models.enums import MessageStatus, Niche
from apps.dashboard.auth import require_auth, get_user_context

router = APIRouter(prefix="/campaigns", tags=["campaigns"])
templates = Jinja2Templates(directory="apps/dashboard/templates")


async def _header_stats(db: AsyncSession) -> dict:
    total_leads = await db.scalar(
        select(func.count(Company.company_id)).where(Company.is_deleted == False)
    )
    tier_a = await db.scalar(
        select(func.count(Company.company_id)).where(
            and_(Company.tier == LeadTier.TIER_A, Company.is_deleted == False)
        )
    )
    tier_b = await db.scalar(
        select(func.count(Company.company_id)).where(
            and_(Company.tier == LeadTier.TIER_B, Company.is_deleted == False)
        )
    )
    return {"total_leads": total_leads or 0, "tier_a": tier_a or 0, "tier_b": tier_b or 0}


@router.get("", response_class=HTMLResponse)
async def campaigns_page(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
    status: Optional[str] = Query(None),
):
    stmt = select(Campaign).order_by(desc(Campaign.created_at))
    if status:
        stmt = stmt.where(Campaign.status == status)

    campaigns = (await db.execute(stmt)).scalars().all()
    thirty_days_ago = datetime.utcnow() - timedelta(days=30)
    campaign_data = []
    emails_sent_30d = 0

    for campaign in campaigns:
        sequence_count = await db.scalar(
            select(func.count(SequenceStep.step_id)).where(
                SequenceStep.campaign_id == campaign.campaign_id
            )
        ) or 0
        variant_count = await db.scalar(
            select(func.count(EmailVariant.variant_id)).where(
                EmailVariant.campaign_id == campaign.campaign_id
            )
        ) or 0
        active_variant_count = await db.scalar(
            select(func.count(EmailVariant.variant_id)).where(
                EmailVariant.campaign_id == campaign.campaign_id,
                EmailVariant.active == True,
            )
        ) or 0
        sent_count = await db.scalar(
            select(func.count(OutboundMessage.message_id)).where(
                OutboundMessage.campaign_id == campaign.campaign_id,
                OutboundMessage.sent_at >= thirty_days_ago,
                OutboundMessage.status == MessageStatus.SENT,
            )
        ) or 0
        variant_stats = await db.execute(
            select(
                func.coalesce(func.sum(EmailVariant.sends), 0),
                func.coalesce(func.sum(EmailVariant.replies), 0),
                func.coalesce(func.sum(EmailVariant.positive_replies), 0),
            ).where(EmailVariant.campaign_id == campaign.campaign_id)
        )
        sends, replies, positive_replies = variant_stats.one()
        reply_rate = round((replies / sends * 100) if sends else 0, 1)
        deals_count = await db.scalar(
            select(func.count(Deal.deal_id)).where(
                Deal.source_campaign_id == campaign.campaign_id
            )
        ) or 0
        emails_sent_30d += sent_count
        campaign_data.append(
            {
                "campaign": campaign,
                "deals_count": deals_count,
                "sequence_count": sequence_count,
                "variant_count": variant_count,
                "active_variant_count": active_variant_count,
                "emails_sent_30d": sent_count,
                "sends": sends,
                "replies": replies,
                "positive_replies": positive_replies,
                "reply_rate": reply_rate,
            }
        )

    return templates.TemplateResponse(
        request,
        "campaigns/index.html",
        {
            "request": request,
            "stats": await _header_stats(db),
            "user": get_user_context(current_user),
            "campaigns": campaign_data,
            "total_campaigns": len(campaign_data),
            "active_campaigns": sum(
                1 for item in campaign_data if item["campaign"].status == "active"
            ),
            "emails_sent_30d": emails_sent_30d,
            "status_filter": status,
        },
    )


@router.get("/create", response_class=HTMLResponse)
async def create_campaign_form(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    return templates.TemplateResponse(
        request,
        "campaigns/create.html",
        {
            "request": request,
            "user": get_user_context(current_user),
            "stats": await _header_stats(db),
            "niches": list(Niche),
        },
    )


@router.post("/create")
async def create_campaign(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
    name: str = Form(...),
    status: str = Form("draft"),
    language: str = Form("it"),
    niche_filter: str = Form(""),
    tier_filter: str = Form(""),
    daily_cap_override: Optional[int] = Form(None),
):
    campaign = Campaign(
        campaign_id=str(uuid4()),
        name=name,
        status=status,
        language=language,
        niche_filter=Niche(niche_filter) if niche_filter else None,
        tier_filter=tier_filter or None,
        daily_cap_override=daily_cap_override,
    )
    db.add(campaign)
    await db.flush()

    delays = (0, 4, 10)
    for step_number, delay in enumerate(delays, start=1):
        step = SequenceStep(
            step_id=str(uuid4()),
            campaign_id=campaign.campaign_id,
            step_number=step_number,
            delay_business_days=delay,
            prompt_template_ref=f"campaign_step_{step_number}",
        )
        db.add(step)
        for label in ("A", "B"):
            if label == "A":
                subject_template = "Possiamo migliorare la presenza online di {{ business_name }}?"
                opener_style = "Buongiorno, team di {{ business_name }}."
                cta_style = "Le farebbe piacere dare un'occhiata?"
            else:
                subject_template = "Una proposta per {{ business_name }} a {{ city }}"
                opener_style = "Buongiorno, sono Haris di DaimoArc."
                cta_style = "Se può essere utile, risponda a questa email."
            db.add(
                EmailVariant(
                    variant_id=str(uuid4()),
                    campaign_id=campaign.campaign_id,
                    step_number=step_number,
                    label=label,
                    subject_template=subject_template,
                    opener_style=opener_style,
                    cta_style=cta_style,
                    active=True,
                    sends=0,
                    replies=0,
                    positive_replies=0,
                )
            )

    await db.commit()
    return RedirectResponse(url=f"/campaigns/{campaign.campaign_id}", status_code=303)


@router.get("/{campaign_id}", response_class=HTMLResponse)
async def campaign_detail(
    campaign_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    campaign = await db.get(Campaign, campaign_id)
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")

    sequences = (
        await db.execute(
            select(SequenceStep)
            .where(SequenceStep.campaign_id == campaign_id)
            .order_by(SequenceStep.step_number)
        )
    ).scalars().all()
    variants = (
        await db.execute(
            select(EmailVariant)
            .where(EmailVariant.campaign_id == campaign_id)
            .order_by(EmailVariant.step_number, EmailVariant.label)
        )
    ).scalars().all()

    grouped_variants = {
        step: [variant for variant in variants if variant.step_number == step]
        for step in range(1, 4)
    }
    total_sends = sum(variant.sends or 0 for variant in variants)
    total_replies = sum(variant.replies or 0 for variant in variants)
    total_positive = sum(variant.positive_replies or 0 for variant in variants)

    return templates.TemplateResponse(
        request,
        "campaigns/detail.html",
        {
            "request": request,
            "stats": await _header_stats(db),
            "user": get_user_context(current_user),
            "campaign": campaign,
            "sequences": sequences,
            "variants": grouped_variants,
            "total_sends": total_sends,
            "total_replies": total_replies,
            "total_positive": total_positive,
            "reply_rate": round((total_replies / total_sends * 100) if total_sends else 0, 1),
        },
    )


@router.post("/{campaign_id}/status")
async def update_campaign_status(
    campaign_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
    status: str = Form(...),
):
    campaign = await db.get(Campaign, campaign_id)
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")
    if status not in {"draft", "active", "paused", "completed"}:
        raise HTTPException(status_code=400, detail="Invalid campaign status")
    campaign.status = status
    await db.commit()
    return RedirectResponse(url=f"/campaigns/{campaign_id}", status_code=303)


@router.post("/{campaign_id}/sequence/{step_id}")
async def update_sequence_step(
    campaign_id: str,
    step_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
    delay_business_days: int = Form(...),
):
    step = await db.get(SequenceStep, step_id)
    if not step or step.campaign_id != campaign_id:
        raise HTTPException(status_code=404, detail="Sequence step not found")
    if delay_business_days < 0:
        raise HTTPException(status_code=400, detail="Delay cannot be negative")
    step.delay_business_days = delay_business_days
    await db.commit()
    return RedirectResponse(url=f"/campaigns/{campaign_id}", status_code=303)


@router.post("/{campaign_id}/variants/{variant_id}/toggle")
async def toggle_variant(
    campaign_id: str,
    variant_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    variant = await db.get(EmailVariant, variant_id)
    if not variant or variant.campaign_id != campaign_id:
        raise HTTPException(status_code=404, detail="Variant not found")
    variant.active = not bool(variant.active)
    await db.commit()
    return RedirectResponse(url=f"/campaigns/{campaign_id}", status_code=303)
