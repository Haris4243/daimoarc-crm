"""CSV Export - data portability for external CRM import."""
from fastapi import APIRouter, Request, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import select, func, outerjoin, and_, desc
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from typing import Optional
from datetime import datetime
import csv
import io

from apps.api.database import get_db
from apps.api.models import (
    Company, Contact, LeadTier, NicheCategory, CompanyStatus, City,
    OutboundMessage, InboundMessage, MessageStatus, Deal, DealStage,
    Project, Task, Note
)
from apps.dashboard.auth import get_current_user, require_auth

router = APIRouter(prefix="/export", tags=["export"])


@router.get("/companies.csv")
async def export_companies_csv(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: "User" = Depends(require_auth),
    niche: Optional[str] = Query(None),
    tier: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    city: Optional[str] = Query(None),
):
    """Export companies with primary contact and latest status as CSV."""

    # Build base query
    query = select(Company).where(Company.is_deleted == False)

    # Apply filters
    if niche:
        query = query.where(Company.niche == NicheCategory(niche))
    if tier:
        query = query.where(Company.tier == LeadTier(tier))
    if status:
        query = query.where(Company.status == CompanyStatus(status))
    if city:
        query = query.where(Company.city == city)

    # Order by created_at desc
    query = query.order_by(Company.created_at.desc())

    result = await db.execute(query)
    companies = result.scalars().all()

    # For each company, get primary contact, latest outbound, latest inbound, deal, project
    company_ids = [c.company_id for c in companies]

    # Get primary contacts (first contact per company)
    contacts_result = await db.execute(
        select(Contact)
        .where(Contact.company_id.in_(company_ids))
        .order_by(Contact.company_id, Contact.is_primary.desc(), Contact.created_at)
    )
    contacts = contacts_result.scalars().all()
    primary_contacts = {}
    for c in contacts:
        if c.company_id not in primary_contacts:
            primary_contacts[c.company_id] = c

    # Get latest outbound message per company
    outbound_subq = select(
        OutboundMessage.company_id,
        func.max(OutboundMessage.sent_at).label("latest_sent")
    ).where(
        and_(
            OutboundMessage.company_id.in_(company_ids),
            OutboundMessage.sent_at.isnot(None)
        )
    ).group_by(OutboundMessage.company_id).subquery()

    latest_outbound_result = await db.execute(
        select(OutboundMessage)
        .join(outbound_subq, and_(
            OutboundMessage.company_id == outbound_subq.c.company_id,
            OutboundMessage.sent_at == outbound_subq.c.latest_sent
        ))
    )
    latest_outbound = {o.company_id: o for o in latest_outbound_result.scalars().all()}

    # Get latest inbound message per company
    inbound_subq = select(
        InboundMessage.company_id,
        func.max(InboundMessage.received_at).label("latest_received")
    ).where(
        InboundMessage.company_id.in_(company_ids)
    ).group_by(InboundMessage.company_id).subquery()

    latest_inbound_result = await db.execute(
        select(InboundMessage)
        .join(inbound_subq, and_(
            InboundMessage.company_id == inbound_subq.c.company_id,
            InboundMessage.received_at == inbound_subq.c.latest_received
        ))
    )
    latest_inbound = {i.company_id: i for i in latest_inbound_result.scalars().all()}

    # Get active deal per company
    deals_result = await db.execute(
        select(Deal)
        .where(and_(Deal.company_id.in_(company_ids), Deal.is_deleted == False))
        .order_by(Deal.company_id, Deal.stage, Deal.created_at.desc())
    )
    deals = deals_result.scalars().all()
    active_deals = {}
    for d in deals:
        if d.company_id not in active_deals:
            active_deals[d.company_id] = d

    # Get active project per company
    projects_result = await db.execute(
        select(Project)
        .where(and_(Project.company_id.in_(company_ids), Project.is_deleted == False))
        .order_by(Project.company_id, Project.created_at.desc())
    )
    projects = projects_result.scalars().all()
    active_projects = {}
    for p in projects:
        if p.company_id not in active_projects:
            active_projects[p.company_id] = p

    # Generate CSV
    output = io.StringIO()
    writer = csv.writer(output)

    # Header row
    writer.writerow([
        "Company ID",
        "Business Name",
        "Niche",
        "Tier",
        "Status",
        "City",
        "Province",
        "Region",
        "Address",
        "Phone (E.164)",
        "Website URL",
        "Website Type",
        "Email",
        "Owner Name",
        "Owner Title",
        "Employee Count",
        "Annual Revenue",
        "Lead Score",
        "Quality Score",
        "Created At",
        "Status Changed At",
        # Primary Contact
        "Contact ID",
        "Contact Name",
        "Contact Email",
        "Contact Phone",
        "Contact Title",
        "Contact Is Primary",
        "Contact Verified",
        "Contact Verified At",
        # Latest Outbound
        "Latest Outbound ID",
        "Latest Outbound Subject",
        "Latest Outbound Status",
        "Latest Outbound Sent At",
        "Latest Outbound Opened At",
        "Latest Outbound Clicked At",
        "Latest Outbound Replied At",
        # Latest Inbound
        "Latest Inbound ID",
        "Latest Inbound Subject",
        "Latest Inbound Classification",
        "Latest Inbound Received At",
        "Latest Inbound Has Attachments",
        # Deal
        "Deal ID",
        "Deal Stage",
        "Deal Value (EUR)",
        "Deal Services",
        "Deal Created At",
        "Deal Won At",
        # Project
        "Project ID",
        "Project Name",
        "Project Status",
        "Project Progress %",
        "Project Start Date",
        "Project Target End Date",
        "Project Actual End Date",
    ])

    # Data rows
    for company in companies:
        contact = primary_contacts.get(company.company_id)
        outbound = latest_outbound.get(company.company_id)
        inbound = latest_inbound.get(company.company_id)
        deal = active_deals.get(company.company_id)
        project = active_projects.get(company.company_id)

        # Deal services as comma-separated string
        deal_services = ""
        if deal:
            services = []
            if deal.service_website: services.append("Website")
            if deal.service_seo: services.append("SEO")
            if deal.service_ads: services.append("Ads")
            if deal.service_ai: services.append("AI")
            if deal.service_maintenance: services.append("Maintenance")
            deal_services = ", ".join(services)

        writer.writerow([
            str(company.company_id),
            company.business_name or "",
            company.niche.value if company.niche else "",
            company.tier.value if company.tier else "",
            company.status.value if company.status else "",
            company.city or "",
            company.province or "",
            company.region or "",
            company.address or "",
            company.phone_e164 or "",
            company.website_url or "",
            company.website_type.value if company.website_type else "",
            company.email or "",
            company.owner_name or "",
            company.owner_title or "",
            company.employee_count or "",
            company.annual_revenue or "",
            company.lead_score or "",
            company.quality_score or "",
            company.created_at.isoformat() if company.created_at else "",
            company.status_changed_at.isoformat() if company.status_changed_at else "",
            # Contact
            str(contact.contact_id) if contact else "",
            contact.full_name if contact else "",
            contact.email if contact else "",
            contact.phone_e164 if contact else "",
            contact.title if contact else "",
            "true" if contact and contact.is_primary else "false",
            "true" if contact and contact.verified else "false",
            contact.verified_at.isoformat() if contact and contact.verified_at else "",
            # Latest Outbound
            str(outbound.outbound_id) if outbound else "",
            outbound.subject if outbound else "",
            outbound.status.value if outbound and outbound.status else "",
            outbound.sent_at.isoformat() if outbound and outbound.sent_at else "",
            outbound.opened_at.isoformat() if outbound and outbound.opened_at else "",
            outbound.clicked_at.isoformat() if outbound and outbound.clicked_at else "",
            outbound.replied_at.isoformat() if outbound and outbound.replied_at else "",
            # Latest Inbound
            str(inbound.inbound_id) if inbound else "",
            inbound.subject if inbound else "",
            inbound.classification.value if inbound and inbound.classification else "",
            inbound.received_at.isoformat() if inbound and inbound.received_at else "",
            "true" if inbound and inbound.has_attachments else "false",
            # Deal
            str(deal.deal_id) if deal else "",
            deal.stage.value if deal and deal.stage else "",
            deal.value_eur or "",
            deal_services,
            deal.created_at.isoformat() if deal and deal.created_at else "",
            deal.won_at.isoformat() if deal and deal.won_at else "",
            # Project
            str(project.project_id) if project else "",
            project.name if project else "",
            project.status.value if project and project.status else "",
            project.progress_pct or "",
            project.start_date.isoformat() if project and project.start_date else "",
            project.target_end_date.isoformat() if project and project.target_end_date else "",
            project.actual_end_date.isoformat() if project and project.actual_end_date else "",
        ])

    # Return as streaming response
    output.seek(0)
    filename = f"companies_export_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.csv"

    return StreamingResponse(
        io.BytesIO(output.getvalue().encode('utf-8')),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )


@router.get("/deals.csv")
async def export_deals_csv(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: "User" = Depends(require_auth),
    stage: Optional[str] = Query(None),
):
    """Export deals as CSV."""
    query = select(Deal).where(Deal.is_deleted == False)

    if stage:
        query = query.where(Deal.stage == DealStage(stage))

    query = query.order_by(Deal.created_at.desc())
    result = await db.execute(query)
    deals = result.scalars().all()

    output = io.StringIO()
    writer = csv.writer(output)

    writer.writerow([
        "Deal ID", "Company ID", "Company Name", "Stage", "Value (EUR)",
        "Service Website", "Service SEO", "Service Ads", "Service AI", "Service Maintenance",
        "Source", "Notes", "Created At", "Stage Changed At", "Won At", "Lost At", "Lost Reason"
    ])

    for deal in deals:
        company = await db.get(Company, deal.company_id)
        services = "Website" if deal.service_website else ""
        services += ", SEO" if deal.service_seo else ""
        services += ", Ads" if deal.service_ads else ""
        services += ", AI" if deal.service_ai else ""
        services += ", Maintenance" if deal.service_maintenance else ""

        writer.writerow([
            str(deal.deal_id),
            str(deal.company_id),
            company.business_name if company else "",
            deal.stage.value if deal.stage else "",
            deal.value_eur or "",
            "true" if deal.service_website else "false",
            "true" if deal.service_seo else "false",
            "true" if deal.service_ads else "false",
            "true" if deal.service_ai else "false",
            "true" if deal.service_maintenance else "false",
            deal.source or "",
            deal.notes or "",
            deal.created_at.isoformat() if deal.created_at else "",
            deal.stage_changed_at.isoformat() if deal.stage_changed_at else "",
            deal.won_at.isoformat() if deal.won_at else "",
            deal.lost_at.isoformat() if deal.lost_at else "",
            deal.lost_reason or "",
        ])

    output.seek(0)
    filename = f"deals_export_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.csv"

    return StreamingResponse(
        io.BytesIO(output.getvalue().encode('utf-8')),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )


@router.get("/projects.csv")
async def export_projects_csv(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: "User" = Depends(require_auth),
    status: Optional[str] = Query(None),
):
    """Export projects as CSV."""
    from apps.api.models import ProjectStatus

    query = select(Project).where(Project.is_deleted == False)

    if status:
        query = query.where(Project.status == ProjectStatus(status))

    query = query.order_by(Project.created_at.desc())
    result = await db.execute(query)
    projects = result.scalars().all()

    output = io.StringIO()
    writer = csv.writer(output)

    writer.writerow([
        "Project ID", "Company ID", "Company Name", "Deal ID", "Name", "Status",
        "Progress %", "Start Date", "Target End Date", "Actual End Date",
        "Domain", "Hosting Provider", "Hosting Notes", "Created At", "Updated At"
    ])

    for project in projects:
        company = await db.get(Company, project.company_id)
        writer.writerow([
            str(project.project_id),
            str(project.company_id),
            company.business_name if company else "",
            str(project.deal_id) if project.deal_id else "",
            project.name,
            project.status.value if project.status else "",
            project.progress_pct or "",
            project.start_date.isoformat() if project.start_date else "",
            project.target_end_date.isoformat() if project.target_end_date else "",
            project.actual_end_date.isoformat() if project.actual_end_date else "",
            project.domain or "",
            project.hosting_provider or "",
            project.hosting_notes or "",
            project.created_at.isoformat() if project.created_at else "",
            project.updated_at.isoformat() if project.updated_at else "",
        ])

    output.seek(0)
    filename = f"projects_export_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.csv"

    return StreamingResponse(
        io.BytesIO(output.getvalue().encode('utf-8')),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )