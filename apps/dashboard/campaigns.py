"""Campaigns page - marketing campaigns and sequences."""
from datetime import datetime, timedelta
from typing import Optional, List

from fastapi import APIRouter, Request, Depends, Query, Form
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select, func, and_, or_, desc
from sqlalchemy.orm import selectinload
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.database import get_db
from apps.api.models import User, Company, Campaign, OutboundMessage, LeadTier
from apps.api.models.crm import Deal, Project
from apps.api.models.enums import MessageStatus
from apps.dashboard.auth import get_current_user, require_auth, get_user_context

router = APIRouter(prefix="/campaigns", tags=["campaigns"])
templates = Jinja2Templates(directory="apps/dashboard/templates")


@router.get("", response_class=HTMLResponse)
async def campaigns_page(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
    status: Optional[str] = Query(None),
):
    """Campaigns overview page."""
    # Get all campaigns with their outbound messages
    stmt = select(Campaign).order_by(desc(Campaign.created_at))

    if status:
        stmt = stmt.where(Campaign.status == status)

    result = await db.execute(stmt)
    campaigns = result.scalars().all()

    # Calculate stats
    total_campaigns = len(campaigns)
    active_campaigns = sum(1 for c in campaigns if c.status == "active")

    # Count emails sent in last 30 days per campaign
    thirty_days_ago = datetime.utcnow() - timedelta(days=30)
    emails_sent_30d = 0

    for campaign in campaigns:
        msg_stmt = select(func.count(OutboundMessage.message_id)).where(
            OutboundMessage.campaign_id == campaign.campaign_id,
            OutboundMessage.sent_at >= thirty_days_ago,
            OutboundMessage.status == MessageStatus.SENT
        )
        count = await db.scalar(msg_stmt)
        emails_sent_30d += count or 0

    # Get related data for each campaign (deals count, emails sent)
    campaign_data = []
    for campaign in campaigns:
        deals_stmt = select(func.count(Deal.deal_id)).where(Deal.source_campaign_id == campaign.campaign_id)
        deals_count = await db.scalar(deals_stmt) or 0

        projects_stmt = select(func.count(Project.project_id)).join(Deal).where(Deal.source_campaign_id == campaign.campaign_id)
        projects_count = await db.scalar(projects_stmt) or 0

        # Get emails sent in last 30 days for this campaign
        msg_stmt = select(func.count(OutboundMessage.message_id)).where(
            OutboundMessage.campaign_id == campaign.campaign_id,
            OutboundMessage.sent_at >= thirty_days_ago,
            OutboundMessage.status == MessageStatus.SENT
        )
        campaign_emails_sent = await db.scalar(msg_stmt) or 0

        campaign_data.append({
            "campaign": campaign,
            "deals_count": deals_count,
            "projects_count": projects_count,
            "emails_sent_30d": campaign_emails_sent,
        })

    # Get stats for header
    total_leads = await db.scalar(select(func.count(Company.company_id)).where(Company.is_deleted == False))
    tier_a = await db.scalar(select(func.count(Company.company_id)).where(and_(Company.tier == LeadTier.TIER_A, Company.is_deleted == False)))
    tier_b = await db.scalar(select(func.count(Company.company_id)).where(and_(Company.tier == LeadTier.TIER_B, Company.is_deleted == False)))

    stats = {
        "total_leads": total_leads or 0,
        "tier_a": tier_a or 0,
        "tier_b": tier_b or 0,
    }

    return templates.TemplateResponse(request, "campaigns/index.html", {
        "request": request,
        "stats": stats,
        "user": get_user_context(current_user),
        "campaigns": campaign_data,
        "total_campaigns": total_campaigns,
        "active_campaigns": active_campaigns,
        "emails_sent_30d": emails_sent_30d,
        "status_filter": status,
    })


@router.get("/create", response_class=HTMLResponse)
async def create_campaign_form(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Show create campaign form."""
    # Get stats for header
    total_leads = await db.scalar(select(func.count(Company.company_id)).where(Company.is_deleted == False))
    tier_a = await db.scalar(select(func.count(Company.company_id)).where(and_(Company.tier == LeadTier.TIER_A, Company.is_deleted == False)))
    tier_b = await db.scalar(select(func.count(Company.company_id)).where(and_(Company.tier == LeadTier.TIER_B, Company.is_deleted == False)))

    stats = {
        "total_leads": total_leads or 0,
        "tier_a": tier_a or 0,
        "tier_b": tier_b or 0,
    }

    return templates.TemplateResponse(request, "campaigns/create.html", {
        "request": request,
        "user": get_user_context(current_user),
        "stats": stats,
    })


@router.post("/create", response_class=HTMLResponse)
async def create_campaign(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
    name: str = Form(...),
    status: str = Form("draft"),
    language: str = Form("it"),
):
    """Create a new campaign."""
    from uuid import uuid4

    campaign = Campaign(
        campaign_id=str(uuid4()),
        name=name,
        status=status,
        language=language,
    )

    db.add(campaign)
    await db.commit()
    await db.refresh(campaign)

    return RedirectResponse(url="/campaigns", status_code=303)