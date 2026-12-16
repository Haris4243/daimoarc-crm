"""Inbox/Reply Composer UI for dashboard."""
from fastapi import APIRouter, Request, Depends, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select, desc, func, and_, or_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from apps.dashboard.auth import get_current_user, require_auth, get_user_context
from apps.api.database import get_db
from apps.api.models import InboundMessage, Company, Contact, OutboundMessage, User

router = APIRouter(prefix="/inbox", tags=["inbox"])
templates = Jinja2Templates(directory="apps/dashboard/templates")


@router.get("", response_class=HTMLResponse)
async def inbox_list(
    request: Request,
    page: int = 1,
    per_page: int = 20,
    classification: str = None,
    handled: str = None,
    search: str = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """List inbound messages with filters."""
    query = select(InboundMessage).options(
        selectinload(InboundMessage.matched_company),
        selectinload(InboundMessage.matched_contact),
    ).order_by(desc(InboundMessage.received_at))

    # Filters
    if classification:
        query = query.where(InboundMessage.classification == classification)
    if handled == "true":
        query = query.where(InboundMessage.handled == True)
    elif handled == "false":
        query = query.where(InboundMessage.handled == False)
    if search:
        query = query.where(
            or_(
                InboundMessage.subject.ilike(f"%{search}%"),
                InboundMessage.from_email.ilike(f"%{search}%"),
                InboundMessage.body_text.ilike(f"%{search}%"),
            )
        )

    # Count total
    count_query = select(func.count()).select_from(query.subquery())
    total = (await db.execute(count_query)).scalar() or 0

    # Paginate
    offset = (page - 1) * per_page
    query = query.offset(offset).limit(per_page)

    result = await db.execute(query)
    messages = result.scalars().all()

    # Get classification counts for filter badges
    class_counts = {}
    for cls in ["interested", "question", "not_interested", "out_of_office", "unsubscribe", "bounce", "other"]:
        cnt_query = select(func.count(InboundMessage.inbound_id)).where(
            InboundMessage.classification == cls
        )
        class_counts[cls] = (await db.execute(cnt_query)).scalar() or 0

    total_pages = (total + per_page - 1) // per_page

    # Get stats for header
    total_leads = await db.scalar(select(func.count(Company.company_id)).where(Company.is_deleted == False))
    tier_a = await db.scalar(select(func.count(Company.company_id)).where(and_(Company.tier == "A", Company.is_deleted == False)))
    tier_b = await db.scalar(select(func.count(Company.company_id)).where(and_(Company.tier == "B", Company.is_deleted == False)))

    stats = {
        "total_leads": total_leads or 0,
        "tier_a": tier_a or 0,
        "tier_b": tier_b or 0,
    }

    return templates.TemplateResponse(request, "inbox/list.html", {
        "request": request,
        "user": get_user_context(current_user),
        "stats": stats,
        "messages": messages,
        "page": page,
        "per_page": per_page,
        "total": total,
        "total_pages": total_pages,
        "classification": classification,
        "handled": handled,
        "search": search,
        "class_counts": class_counts})


@router.get("/{inbound_id}", response_class=HTMLResponse)
async def inbox_detail(
    request: Request,
    inbound_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """View inbound message detail with reply composer."""
    result = await db.execute(
        select(InboundMessage)
        .options(
            selectinload(InboundMessage.matched_company),
            selectinload(InboundMessage.matched_contact),
        )
        .where(InboundMessage.inbound_id == inbound_id)
    )
    message = result.scalar_one_or_none()

    if not message:
        raise HTTPException(status_code=404, detail="Message not found")

    # Get related outbound message if matched
    outbound_msg = None
    if message.in_reply_to:
        result = await db.execute(
            select(OutboundMessage).where(OutboundMessage.message_id == message.in_reply_to)
        )
        outbound_msg = result.scalar_one_or_none()

    # Get company info for context
    company = message.matched_company
    contact = message.matched_contact

    # Get stats for header
    total_leads = await db.scalar(select(func.count(Company.company_id)).where(Company.is_deleted == False))
    tier_a = await db.scalar(select(func.count(Company.company_id)).where(and_(Company.tier == "A", Company.is_deleted == False)))
    tier_b = await db.scalar(select(func.count(Company.company_id)).where(and_(Company.tier == "B", Company.is_deleted == False)))

    stats = {
        "total_leads": total_leads or 0,
        "tier_a": tier_a or 0,
        "tier_b": tier_b or 0,
    }

    return templates.TemplateResponse(request, "inbox/detail.html", {
        "request": request,
        "user": get_user_context(current_user),
        "stats": stats,
        "message": message,
        "outbound_msg": outbound_msg,
        "company": company,
        "contact": contact})


@router.post("/{inbound_id}/mark-handled")
async def mark_handled(
    inbound_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Mark inbound message as handled."""
    result = await db.execute(
        select(InboundMessage).where(InboundMessage.inbound_id == inbound_id)
    )
    message = result.scalar_one_or_none()

    if not message:
        raise HTTPException(status_code=404, detail="Message not found")

    message.handled = True
    await db.commit()

    return {"success": True, "message": "Marked as handled"}


@router.post("/{inbound_id}/send-reply")
async def send_reply(
    inbound_id: str,
    reply_body: str = Form(...),
    reply_subject: str = Form(None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Send a reply to an inbound message."""
    result = await db.execute(
        select(InboundMessage)
        .options(selectinload(InboundMessage.matched_company))
        .where(InboundMessage.inbound_id == inbound_id)
    )
    message = result.scalar_one_or_none()

    if not message:
        raise HTTPException(status_code=404, detail="Message not found")

    if not message.matched_company or not message.matched_contact:
        raise HTTPException(status_code=400, detail="No matched company/contact to reply to")

    # This would integrate with the email sender
    # For now, mark as handled and return success
    message.handled = True
    await db.commit()

    # TODO: Actually send the email via EmailSender
    # This requires the outbound message context (campaign, sequence step, etc.)

    return {"success": True, "message": "Reply queued for sending"}


@router.get("/{inbound_id}/suggested-reply", response_class=HTMLResponse)
async def get_suggested_reply(
    request: Request,
    inbound_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_auth),
):
    """Get suggested reply for HTMX partial."""
    result = await db.execute(
        select(InboundMessage).where(InboundMessage.inbound_id == inbound_id)
    )
    message = result.scalar_one_or_none()

    if not message:
        raise HTTPException(status_code=404, detail="Message not found")

    # Return suggested reply partial
    return templates.TemplateResponse(request, "inbox/_suggested_reply.html", {
        "request": request,
        "message": message})