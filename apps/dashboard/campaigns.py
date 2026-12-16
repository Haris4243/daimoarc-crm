"""Campaigns page - marketing campaigns and sequences."""
from fastapi import APIRouter, Request, Depends
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, and_

from apps.api.database import get_db
from apps.api.models import User, Company, LeadTier
from apps.dashboard.auth import get_current_user, require_auth, get_user_context

router = APIRouter(prefix="/campaigns", tags=["campaigns"])
templates = Jinja2Templates(directory="apps/dashboard/templates")


@router.get("", response_class=HTMLResponse)
async def campaigns_page(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Campaigns overview page."""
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
        "user": get_user_context(current_user)})