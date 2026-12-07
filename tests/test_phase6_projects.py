"""Phase 6 Projects integration tests."""
import pytest
from uuid import uuid4
from datetime import datetime, timedelta, timezone

from apps.api.database import init_db, close_db, get_db
from apps.api.models import Company, Deal, Project, Milestone, ProjectStatus, PaymentStatus
from apps.api.models.enums import DealStage, DealService, CompanyStatus, LeadTier, Niche, WebsiteType, WebsiteStatus
from sqlalchemy import select


@pytest.fixture(scope="function")
async def db_session():
    """Create a fresh database for each test."""
    await init_db()
    async for session in get_db():
        yield session
    await close_db()


def create_test_company(db_session, name, city="Milan", niche=Niche.PLUMBING, tier=LeadTier.TIER_A, status=CompanyStatus.WON):
    """Helper to create a test company."""
    now = datetime.now(timezone.utc)
    # Generate unique phone to avoid unique constraint
    import random
    phone_suffix = random.randint(10000000, 99999999)
    company = Company(
        company_id=str(uuid4()),
        business_name=name,
        city=city,
        niche=niche,
        tier=tier,
        status=status,
        website_url="https://test.com",
        phone_e164=f"+3902{phone_suffix}",
        size_estimate="micro",
        website_type=WebsiteType.OWN_SITE,
        website_status=WebsiteStatus.OK,
        source="test",
        status_changed_at=now,
    )
    db_session.add(company)
    return company


@pytest.mark.asyncio
async def test_create_project_from_deal(db_session):
    """Test creating a project from a won deal."""
    # Create a company
    company = create_test_company(db_session, "Test Company")
    await db_session.commit()
    await db_session.refresh(company)

    # Create a deal
    deal = Deal(
        deal_id=str(uuid4()),
        company_id=company.company_id,
        stage=DealStage.WON,
        value_eur=5000.0,
        services_json=["website", "seo"],
    )
    db_session.add(deal)
    await db_session.commit()

    # Create project from deal
    project = Project(
        project_id=str(uuid4()),
        deal_id=deal.deal_id,
        company_id=company.company_id,
        name="Test Project",
        status=ProjectStatus.ONBOARDING,
        start_date=datetime.utcnow(),
        due_date=datetime.utcnow() + timedelta(days=30),
    )
    db_session.add(project)
    await db_session.commit()
    await db_session.refresh(project)

    assert project.project_id is not None
    assert project.deal_id == deal.deal_id
    assert project.company_id == company.company_id
    assert project.status == ProjectStatus.ONBOARDING

    # Verify relationship
    assert project.deal is not None
    assert project.company is not None


@pytest.mark.asyncio
async def test_project_milestones(db_session):
    """Test creating and managing milestones."""
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload

    # Setup
    company = create_test_company(db_session, "Milestone Test Co", "Rome", Niche.PLUMBING, LeadTier.TIER_B)
    await db_session.commit()
    await db_session.refresh(company)

    project = Project(
        project_id=str(uuid4()),
        company_id=company.company_id,
        name="Milestone Project",
        status=ProjectStatus.IN_DELIVERY,
    )
    db_session.add(project)
    await db_session.commit()
    await db_session.refresh(project)

    # Create milestones
    ms1 = Milestone(
        milestone_id=str(uuid4()),
        project_id=project.project_id,
        milestone="Design Phase",
        due_date=datetime.utcnow() + timedelta(days=7),
    )
    ms2 = Milestone(
        milestone_id=str(uuid4()),
        project_id=project.project_id,
        milestone="Development Phase",
        due_date=datetime.utcnow() + timedelta(days=21),
    )
    db_session.add_all([ms1, ms2])
    await db_session.commit()

    # Verify milestones - reload project with milestones
    stmt = select(Project).options(selectinload(Project.milestones)).where(Project.project_id == project.project_id)
    result = await db_session.execute(stmt)
    project = result.scalars().unique().first()

    assert len(project.milestones) == 2
    assert project.milestones[0].milestone == "Design Phase"
    assert project.milestones[1].milestone == "Development Phase"

    # Complete first milestone
    ms1.done_at = datetime.utcnow()
    ms1.deliverable_link = "https://example.com/design.pdf"
    await db_session.commit()

    # Verify completion
    await db_session.refresh(ms1)
    assert ms1.done_at is not None
    assert ms1.deliverable_link == "https://example.com/design.pdf"

    # Test progress calculation
    stmt = select(Project).options(selectinload(Project.milestones)).where(Project.project_id == project.project_id)
    result = await db_session.execute(stmt)
    project = result.scalars().unique().first()

    total = len(project.milestones)
    completed = sum(1 for m in project.milestones if m.done_at)
    progress = int((completed / total) * 100)
    assert progress == 50


@pytest.mark.asyncio
async def test_project_status_transitions(db_session):
    """Test project status transitions."""
    company = create_test_company(db_session, "Status Test Co", "Naples", Niche.HAIRDRESSER, LeadTier.TIER_A)
    await db_session.commit()
    await db_session.refresh(company)

    project = Project(
        project_id=str(uuid4()),
        company_id=company.company_id,
        name="Status Project",
        status=ProjectStatus.ONBOARDING,
    )
    db_session.add(project)
    await db_session.commit()
    await db_session.refresh(project)

    # Transition through statuses
    project.status = ProjectStatus.IN_DELIVERY
    await db_session.commit()
    assert project.status == ProjectStatus.IN_DELIVERY

    project.status = ProjectStatus.REVIEW
    await db_session.commit()
    assert project.status == ProjectStatus.REVIEW

    project.status = ProjectStatus.LIVE
    await db_session.commit()
    assert project.status == ProjectStatus.LIVE
    assert project.delivered_at is None  # Not set automatically

    # Manually set delivered_at when going live
    project.delivered_at = datetime.utcnow()
    await db_session.commit()
    assert project.delivered_at is not None


@pytest.mark.asyncio
async def test_project_hosting_fields(db_session):
    """Test project hosting and credentials fields."""
    company = create_test_company(db_session, "Hosting Test Co", "Turin", Niche.RESTAURANT, LeadTier.TIER_B)
    await db_session.commit()
    await db_session.refresh(company)

    project = Project(
        project_id=str(uuid4()),
        company_id=company.company_id,
        name="Hosting Project",
        status=ProjectStatus.IN_DELIVERY,
        domain_name="example.com",
        hosting_notes="AWS EC2 t3.medium, RDS PostgreSQL",
        credentials_ref="1Password: DaimoArc/Hosting Test Co",
    )
    db_session.add(project)
    await db_session.commit()
    await db_session.refresh(project)

    assert project.domain_name == "example.com"
    assert project.hosting_notes == "AWS EC2 t3.medium, RDS PostgreSQL"
    assert project.credentials_ref == "1Password: DaimoArc/Hosting Test Co"


@pytest.mark.asyncio
async def test_project_with_payments(db_session):
    """Test project payments relationship."""
    from apps.api.models.crm import Payment
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload

    company = create_test_company(db_session, "Payment Test Co", "Bologna", Niche.MEDICAL_CLINIC, LeadTier.TIER_A)
    await db_session.commit()
    await db_session.refresh(company)

    project = Project(
        project_id=str(uuid4()),
        company_id=company.company_id,
        name="Payment Project",
        status=ProjectStatus.IN_DELIVERY,
    )
    db_session.add(project)
    await db_session.commit()
    await db_session.refresh(project)

    # Add payments
    p1 = Payment(
        payment_id=str(uuid4()),
        project_id=project.project_id,
        kind="deposit",
        amount_eur=2000.0,
        due_date=datetime.utcnow() + timedelta(days=7),
        status=PaymentStatus.PENDING,
    )
    p2 = Payment(
        payment_id=str(uuid4()),
        project_id=project.project_id,
        kind="milestone",
        amount_eur=3000.0,
        due_date=datetime.utcnow() + timedelta(days=30),
        status=PaymentStatus.PENDING,
    )
    db_session.add_all([p1, p2])
    await db_session.commit()

    # Verify payments - reload project with payments
    stmt = select(Project).options(selectinload(Project.payments)).where(Project.project_id == project.project_id)
    result = await db_session.execute(stmt)
    project = result.scalars().unique().first()

    assert len(project.payments) == 2
    total = sum(p.amount_eur for p in project.payments)
    assert total == 5000.0

    # Mark deposit as paid
    p1.status = PaymentStatus.PAID
    p1.paid_at = datetime.utcnow()
    await db_session.commit()

    # Reload with payments
    stmt = select(Project).options(selectinload(Project.payments)).where(Project.project_id == project.project_id)
    result = await db_session.execute(stmt)
    project = result.scalars().unique().first()

    paid = sum(p.amount_eur for p in project.payments if p.status == PaymentStatus.PAID)
    pending = sum(p.amount_eur for p in project.payments if p.status == PaymentStatus.PENDING)
    assert paid == 2000.0
    assert pending == 3000.0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])