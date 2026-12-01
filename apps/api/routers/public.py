"""Public mockup serving routes for DaimoArc CRM."""
from datetime import datetime
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, FileResponse, RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from apps.api.database import get_db
from apps.api.models import Mockup, MockupVariant, MockupVisit, Company
from apps.mockups import MockupGenerator

router = APIRouter(prefix="/m", tags=["public"])


@router.get("/{slug}", response_class=HTMLResponse)
async def serve_public_mockup(
    slug: str,
    request: Request,
    variant: Optional[str] = Query(None, description="Variant name (A, B, C, etc.)"),
    db: AsyncSession = Depends(get_db),
):
    """Serve public mockup HTML with visit tracking."""
    # Find mockup by slug
    result = await db.execute(
        select(Mockup)
        .options(selectinload(Mockup.variants))
        .where(Mockup.slug == slug)
    )
    mockup = result.scalar_one_or_none()

    if not mockup:
        raise HTTPException(status_code=404, detail="Mockup not found")

    # Check if expired
    if mockup.expires_at and mockup.expires_at < datetime.utcnow():
        return HTMLResponse(
            content="<html><body><h1>Mockup Expired</h1><p>This mockup has expired.</p></body></html>",
            status_code=410
        )

    # Get client info for tracking
    client_ip = request.client.host if request.client else "unknown"
    user_agent = request.headers.get("user-agent", "")

    # Simple IP hash (in production, use proper hashing)
    import hashlib
    ip_hash = hashlib.sha256(client_ip.encode()).hexdigest()[:16]

    # Determine device class from UA
    ua_lower = user_agent.lower()
    if "mobile" in ua_lower or "android" in ua_lower or "iphone" in ua_lower:
        ua_class = "mobile"
    elif "tablet" in ua_lower or "ipad" in ua_lower:
        ua_class = "tablet"
    else:
        ua_class = "desktop"

    # Track visit
    visit = MockupVisit(
        mockup_id=mockup.mockup_id,
        ip_hash=ip_hash,
        ua_class=ua_class,
        referrer=request.headers.get("referer"),
    )

    if variant:
        # Find variant
        variant_obj = None
        for v in mockup.variants:
            if v.name.upper() == variant.upper():
                variant_obj = v
                break

        if variant_obj:
            visit.variant_id = variant_obj.variant_id
            variant_obj.visit_count += 1

    mockup.visit_count += 1
    mockup.last_visit_at = datetime.utcnow()
    if not mockup.first_visit_at:
        mockup.first_visit_at = datetime.utcnow()

    db.add(visit)
    await db.commit()

    # Serve the file
    generator = MockupGenerator()

    if variant and variant_obj:
        file_path = generator.storage_path / variant_obj.html_path
    else:
        file_path = generator.storage_path / mockup.html_path

    if file_path.exists():
        return FileResponse(file_path, media_type="text/html")

    raise HTTPException(status_code=404, detail="Mockup file not found")


@router.get("/{slug}/visit", response_class=HTMLResponse)
async def mockup_visit_redirect(
    slug: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Handle click tracking redirect (for email links)."""
    # Same tracking as above, then redirect to the mockup
    result = await db.execute(
        select(Mockup).where(Mockup.slug == slug)
    )
    mockup = result.scalar_one_or_none()

    if not mockup:
        raise HTTPException(status_code=404, detail="Mockup not found")

    # Track visit
    client_ip = request.client.host if request.client else "unknown"
    user_agent = request.headers.get("user-agent", "")

    import hashlib
    ip_hash = hashlib.sha256(client_ip.encode()).hexdigest()[:16]

    ua_lower = user_agent.lower()
    if "mobile" in ua_lower or "android" in ua_lower or "iphone" in ua_lower:
        ua_class = "mobile"
    elif "tablet" in ua_lower or "ipad" in ua_lower:
        ua_class = "tablet"
    else:
        ua_class = "desktop"

    visit = MockupVisit(
        mockup_id=mockup.mockup_id,
        ip_hash=ip_hash,
        ua_class=ua_class,
        referrer=request.headers.get("referer"),
    )

    mockup.visit_count += 1
    mockup.last_visit_at = datetime.utcnow()
    if not mockup.first_visit_at:
        mockup.first_visit_at = datetime.utcnow()

    db.add(visit)
    await db.commit()

    # Redirect to the actual mockup
    return RedirectResponse(url=f"/m/{slug}")