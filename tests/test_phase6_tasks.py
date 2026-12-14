"""Integration tests for Phase 6 Tasks component."""
import pytest
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.models import (
    Company, Deal, Project, Task, TaskStatus, TaskType, TaskPriority,
    ProjectStatus, Niche, CompanyStatus, WebsiteType, WebsiteStatus,
    User
)
from apps.api.models.enums import LeadTier, DealStage
from apps.api.database import init_db, get_db, close_db


@pytest.fixture(scope="function")
async def db_session():
    """Create a fresh database for each test."""
    await init_db()
    async for session in get_db():
        # Clear all tables before test (child tables first due to FK constraints)
        from apps.api.models import (
            Task, Project, Deal, Company, Milestone, Payment, Retainer,
            MockupVariant, Mockup, MockupVisit, MockupApproval, OutboundMessage
        )
        from sqlalchemy import delete
        await session.execute(delete(Task))
        await session.execute(delete(Milestone))
        await session.execute(delete(Payment))
        await session.execute(delete(Retainer))
        await session.execute(delete(Project))
        await session.execute(delete(Deal))
        await session.execute(delete(OutboundMessage))
        await session.execute(delete(MockupVisit))
        await session.execute(delete(MockupApproval))
        await session.execute(delete(MockupVariant))
        await session.execute(delete(Mockup))
        await session.execute(delete(Company))
        await session.commit()
        yield session
    await close_db()


@pytest.fixture
async def sample_user(db_session: AsyncSession):
    """Create a test user."""
    user = User(
        user_id=str(uuid4()),
        email="test@daimoarc.it",
        full_name="Test User",
        hashed_password="hashed",
        is_active=True,
        is_superuser=False,
    )
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


def create_test_company(db_session, name, city="Rome", niche=Niche.PLUMBING, tier="A", status=CompanyStatus.QUALIFIED):
    """Helper to create a test company."""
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
        phone_e164=f"+3906{phone_suffix}",
        size_estimate="micro",
        website_type=WebsiteType.OWN_SITE,
        website_status=WebsiteStatus.OK,
        source="test",
        status_changed_at=datetime.utcnow(),
    )
    db_session.add(company)
    return company


@pytest.fixture
async def sample_company(db_session: AsyncSession):
    """Create a test company."""
    company = create_test_company(db_session, "Test Company SRL")
    await db_session.commit()
    await db_session.refresh(company)
    return company


@pytest.fixture
async def sample_deal(db_session: AsyncSession, sample_company: Company):
    """Create a test deal."""
    from apps.api.models.enums import DealStage
    deal = Deal(
        deal_id=str(uuid4()),
        company_id=sample_company.company_id,
        stage=DealStage.WON.value,
        value_eur=5000.0,
    )
    db_session.add(deal)
    await db_session.commit()
    await db_session.refresh(deal)
    return deal


@pytest.fixture
async def sample_project(db_session: AsyncSession, sample_company: Company, sample_deal: Deal):
    """Create a test project."""
    project = Project(
        project_id=str(uuid4()),
        deal_id=sample_deal.deal_id,
        company_id=sample_company.company_id,
        name="Test Website Project",
        status=ProjectStatus.IN_DELIVERY,
        start_date=datetime.utcnow(),
        due_date=datetime.utcnow() + timedelta(days=30),
    )
    db_session.add(project)
    await db_session.commit()
    await db_session.refresh(project)
    return project


async def test_create_manual_task(db_session: AsyncSession, sample_project: Project):
    """Test creating a manual task."""
    task = Task(
        task_id=str(uuid4()),
        title="Follow up with client on design approval",
        description="Client needs to approve the homepage design before we proceed",
        task_type=TaskType.MANUAL,
        priority=TaskPriority.HIGH,
        due_date=datetime.utcnow() + timedelta(days=2),
        related_type="project",
        related_id=sample_project.project_id,
        status=TaskStatus.PENDING,
    )
    db_session.add(task)
    await db_session.commit()
    await db_session.refresh(task)

    assert task.task_id is not None
    assert task.title == "Follow up with client on design approval"
    assert task.task_type == TaskType.MANUAL
    assert task.priority == TaskPriority.HIGH
    assert task.status == TaskStatus.PENDING
    assert task.related_type == "project"
    assert task.related_id == sample_project.project_id


async def test_task_status_transitions(db_session: AsyncSession, sample_project: Project):
    """Test task status transitions: pending -> in_progress -> done."""
    task = Task(
        task_id=str(uuid4()),
        title="Design review meeting",
        task_type=TaskType.MANUAL,
        priority=TaskPriority.MEDIUM,
        due_date=datetime.utcnow() + timedelta(days=1),
        related_type="project",
        related_id=sample_project.project_id,
        status=TaskStatus.PENDING,
    )
    db_session.add(task)
    await db_session.commit()
    await db_session.refresh(task)

    # Start working on task
    task.status = TaskStatus.IN_PROGRESS
    await db_session.commit()
    await db_session.refresh(task)
    assert task.status == TaskStatus.IN_PROGRESS

    # Complete task
    task.status = TaskStatus.DONE
    task.completed_at = datetime.utcnow()
    await db_session.commit()
    await db_session.refresh(task)
    assert task.status == TaskStatus.DONE
    assert task.completed_at is not None


async def test_task_types(db_session: AsyncSession, sample_company: Company, sample_deal: Deal, sample_project: Project):
    """Test all task types can be created."""
    task_types = [
        (TaskType.MANUAL, "Manual task"),
        (TaskType.REPLY_FOLLOWUP, "Reply follow-up"),
        (TaskType.PROPOSAL_SENT, "Proposal sent"),
        (TaskType.PAYMENT_OVERDUE, "Payment overdue"),
        (TaskType.RETAINER_RENEWAL, "Retainer renewal"),
    ]

    for task_type, title in task_types:
        task = Task(
            task_id=str(uuid4()),
            title=title,
            task_type=task_type,
            priority=TaskPriority.MEDIUM,
            related_type="project" if task_type != TaskType.RETAINER_RENEWAL else "company",
            related_id=sample_project.project_id if task_type != TaskType.RETAINER_RENEWAL else sample_company.company_id,
            status=TaskStatus.PENDING,
        )
        db_session.add(task)

    await db_session.commit()

    result = await db_session.execute(select(Task))
    tasks = result.scalars().all()
    assert len(tasks) == 5
    for t, (tt, _) in zip(tasks, task_types):
        assert t.task_type == tt


async def test_task_priorities(db_session: AsyncSession, sample_project: Project):
    """Test all task priorities can be set."""
    priorities = [
        TaskPriority.LOW,
        TaskPriority.MEDIUM,
        TaskPriority.HIGH,
        TaskPriority.URGENT,
    ]

    for i, priority in enumerate(priorities):
        task = Task(
            task_id=str(uuid4()),
            title=f"Priority {priority.value} task",
            task_type=TaskType.MANUAL,
            priority=priority,
            related_type="project",
            related_id=sample_project.project_id,
            status=TaskStatus.PENDING,
        )
        db_session.add(task)

    await db_session.commit()

    result = await db_session.execute(select(Task))
    tasks = result.scalars().all()
    assert len(tasks) == 4
    for t, p in zip(tasks, priorities):
        assert t.priority == p


async def test_task_related_entities(db_session: AsyncSession, sample_company: Company, sample_deal: Deal, sample_project: Project):
    """Test tasks can be linked to different entity types."""
    entities = [
        ("project", sample_project.project_id),
        ("deal", sample_deal.deal_id),
        ("company", sample_company.company_id),
    ]

    for related_type, related_id in entities:
        task = Task(
            task_id=str(uuid4()),
            title=f"Task for {related_type}",
            task_type=TaskType.MANUAL,
            priority=TaskPriority.MEDIUM,
            related_type=related_type,
            related_id=related_id,
            status=TaskStatus.PENDING,
        )
        db_session.add(task)

    await db_session.commit()

    result = await db_session.execute(select(Task))
    tasks = result.scalars().all()
    assert len(tasks) == 3
    for t, (rt, _) in zip(tasks, entities):
        assert t.related_type == rt


async def test_task_due_date_and_overdue(db_session: AsyncSession, sample_project: Project):
    """Test task due dates and overdue logic."""
    now = datetime.utcnow()

    # Overdue task
    overdue_task = Task(
        task_id=str(uuid4()),
        title="Overdue task",
        task_type=TaskType.MANUAL,
        priority=TaskPriority.HIGH,
        due_date=now - timedelta(days=2),
        related_type="project",
        related_id=sample_project.project_id,
        status=TaskStatus.PENDING,
    )

    # Due soon task
    due_soon_task = Task(
        task_id=str(uuid4()),
        title="Due soon task",
        task_type=TaskType.MANUAL,
        priority=TaskPriority.MEDIUM,
        due_date=now + timedelta(days=1),
        related_type="project",
        related_id=sample_project.project_id,
        status=TaskStatus.PENDING,
    )

    # Future task
    future_task = Task(
        task_id=str(uuid4()),
        title="Future task",
        task_type=TaskType.MANUAL,
        priority=TaskPriority.LOW,
        due_date=now + timedelta(days=10),
        related_type="project",
        related_id=sample_project.project_id,
        status=TaskStatus.PENDING,
    )

    # No due date
    no_due_task = Task(
        task_id=str(uuid4()),
        title="No due date task",
        task_type=TaskType.MANUAL,
        priority=TaskPriority.LOW,
        due_date=None,
        related_type="project",
        related_id=sample_project.project_id,
        status=TaskStatus.PENDING,
    )

    db_session.add_all([overdue_task, due_soon_task, future_task, no_due_task])
    await db_session.commit()

    # Query overdue tasks
    result = await db_session.execute(
        select(Task).where(
            Task.due_date < now,
            Task.status.in_([TaskStatus.PENDING, TaskStatus.IN_PROGRESS])
        )
    )
    overdue = result.scalars().all()
    assert len(overdue) == 1
    assert overdue[0].title == "Overdue task"

    # Query due soon tasks (within 3 days)
    cutoff = now + timedelta(days=3)
    result = await db_session.execute(
        select(Task).where(
            Task.due_date <= cutoff,
            Task.due_date >= now,
            Task.status.in_([TaskStatus.PENDING, TaskStatus.IN_PROGRESS])
        )
    )
    due_soon = result.scalars().all()
    assert len(due_soon) == 1
    assert due_soon[0].title == "Due soon task"


async def test_task_auto_generated_types(db_session: AsyncSession, sample_project: Project):
    """Test TaskAutoGenerated enum values."""
    from apps.api.models.enums import TaskAutoGenerated

    auto_types = [
        TaskAutoGenerated.REPLY_WITHIN_24H,
        TaskAutoGenerated.NO_ACTIVITY_3D,
        TaskAutoGenerated.PROPOSAL_NO_ANSWER,
        TaskAutoGenerated.REMINDER,
        TaskAutoGenerated.NONE,
    ]

    for auto_type in auto_types:
        task = Task(
            task_id=str(uuid4()),
            title=f"Auto task {auto_type.value}",
            task_type=TaskType.REPLY_FOLLOWUP if auto_type != TaskAutoGenerated.NONE else TaskType.MANUAL,
            priority=TaskPriority.MEDIUM,
            related_type="project",
            related_id=sample_project.project_id,
            status=TaskStatus.PENDING,
            auto_generated=auto_type,
        )
        db_session.add(task)

    await db_session.commit()

    result = await db_session.execute(select(Task))
    tasks = result.scalars().all()
    assert len(tasks) == 5
    for t, at in zip(tasks, auto_types):
        assert t.auto_generated == at


async def test_task_completed_at_on_done(db_session: AsyncSession, sample_project: Project):
    """Test completed_at is set when marking done."""
    task = Task(
        task_id=str(uuid4()),
        title="Task to complete",
        task_type=TaskType.MANUAL,
        priority=TaskPriority.MEDIUM,
        related_type="project",
        related_id=sample_project.project_id,
        status=TaskStatus.PENDING,
    )
    db_session.add(task)
    await db_session.commit()
    await db_session.refresh(task)

    assert task.completed_at is None

    # Mark as done
    task.status = TaskStatus.DONE
    task.completed_at = datetime.utcnow()
    await db_session.commit()
    await db_session.refresh(task)

    assert task.completed_at is not None

    # Reopen - completed_at should be cleared
    task.status = TaskStatus.PENDING
    task.completed_at = None
    await db_session.commit()
    await db_session.refresh(task)

    assert task.completed_at is None


async def test_task_ordering(db_session: AsyncSession, sample_project: Project):
    """Test task ordering: overdue first, then due soon, then by priority."""
    now = datetime.utcnow()

    tasks_data = [
        ("Future Low", TaskPriority.LOW, now + timedelta(days=10)),
        ("Future High", TaskPriority.HIGH, now + timedelta(days=10)),
        ("Due Soon Medium", TaskPriority.MEDIUM, now + timedelta(days=1)),
        ("Overdue Low", TaskPriority.LOW, now - timedelta(days=1)),
        ("Overdue Urgent", TaskPriority.URGENT, now - timedelta(days=2)),
    ]

    for title, priority, due_date in tasks_data:
        task = Task(
            task_id=str(uuid4()),
            title=title,
            task_type=TaskType.MANUAL,
            priority=priority,
            due_date=due_date,
            related_type="project",
            related_id=sample_project.project_id,
            status=TaskStatus.PENDING,
        )
        db_session.add(task)

    await db_session.commit()

    # Query with same ordering as tasks_list endpoint
    from sqlalchemy import case, and_
    stmt = select(Task).where(Task.related_type == "project", Task.related_id == sample_project.project_id).order_by(
        case(
            (and_(Task.due_date < now, Task.status.in_([TaskStatus.PENDING, TaskStatus.IN_PROGRESS])), 0),
            (and_(Task.due_date <= now + timedelta(days=3), Task.status.in_([TaskStatus.PENDING, TaskStatus.IN_PROGRESS])), 1),
            else_=2
        ),
        case(
            (Task.priority == TaskPriority.URGENT, 0),
            (Task.priority == TaskPriority.HIGH, 1),
            (Task.priority == TaskPriority.MEDIUM, 2),
            (Task.priority == TaskPriority.LOW, 3),
            else_=4
        ),
        Task.due_date.asc().nullslast(),
        Task.created_at.desc()
    )

    result = await db_session.execute(stmt)
    tasks = result.scalars().all()

    # First should be overdue urgent, then overdue low, then due soon medium, then future high, then future low
    assert tasks[0].title == "Overdue Urgent"
    assert tasks[1].title == "Overdue Low"
    assert tasks[2].title == "Due Soon Medium"
    assert tasks[3].title == "Future High"
    assert tasks[4].title == "Future Low"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])