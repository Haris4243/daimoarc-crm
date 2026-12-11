"""Tasks router for DaimoArc CRM - Tasks, reminders, auto-generated from events."""
from datetime import datetime, timedelta
from typing import Optional, List
from uuid import uuid4

from fastapi import APIRouter, Request, Depends, Form, Query, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select, func, and_, or_, case
from sqlalchemy.orm import joinedload, selectinload

from apps.dashboard.auth import get_current_user, require_auth
from apps.api.database import get_db
from apps.api.models.crm import Task, Project, Deal
from apps.api.models.companies import Company
from apps.api.models.enums import TaskType, TaskPriority

router = APIRouter(prefix="/tasks", tags=["tasks"])
templates = Jinja2Templates(directory="apps/dashboard/templates")


@router.get("", response_class=HTMLResponse)
async def tasks_list(
    request: Request,
    status: Optional[str] = Query(None),
    task_type: Optional[str] = Query(None),
    priority: Optional[str] = Query(None),
    related_type: Optional[str] = Query(None),
    related_id: Optional[str] = Query(None),
    overdue_only: bool = Query(False),
    due_soon: bool = Query(False),
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=200),
    db=Depends(get_db),
    user=Depends(get_current_user),
):
    """List all tasks with filters."""
    from apps.api.models.crm import TaskStatus

    stmt = select(Task).options(
        joinedload(Task.project).joinedload(Project.company),
        joinedload(Task.deal).joinedload(Deal.company),
    )

    # Apply filters
    if status:
        try:
            status_enum = TaskStatus(status)
            stmt = stmt.where(Task.status == status_enum)
        except ValueError:
            pass

    if task_type:
        try:
            type_enum = TaskType(task_type)
            stmt = stmt.where(Task.task_type == type_enum)
        except ValueError:
            pass

    if priority:
        try:
            priority_enum = TaskPriority(priority)
            stmt = stmt.where(Task.priority == priority_enum)
        except ValueError:
            pass

    if related_type:
        stmt = stmt.where(Task.related_type == related_type)

    if related_id:
        stmt = stmt.where(Task.related_id == related_id)

    if overdue_only:
        now = datetime.utcnow()
        stmt = stmt.where(
            and_(
                Task.due_date < now,
                Task.status.in_([TaskStatus.PENDING, TaskStatus.IN_PROGRESS])
            )
        )

    if due_soon:
        cutoff = datetime.utcnow() + timedelta(days=3)
        stmt = stmt.where(
            and_(
                Task.due_date <= cutoff,
                Task.due_date >= datetime.utcnow(),
                Task.status.in_([TaskStatus.PENDING, TaskStatus.IN_PROGRESS])
            )
        )

    # Order: overdue first, then due soon, then by priority, then created
    now = datetime.utcnow()
    stmt = stmt.order_by(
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

    # Pagination
    offset = (page - 1) * per_page
    stmt = stmt.offset(offset).limit(per_page)

    result = await db.execute(stmt)
    tasks = result.scalars().unique().all()

    # Get total count
    count_stmt = select(func.count(Task.task_id))
    if status:
        try:
            status_enum = TaskStatus(status)
            count_stmt = count_stmt.where(Task.status == status_enum)
        except ValueError:
            pass
    if task_type:
        try:
            type_enum = TaskType(task_type)
            count_stmt = count_stmt.where(Task.task_type == type_enum)
        except ValueError:
            pass
    if priority:
        try:
            priority_enum = TaskPriority(priority)
            count_stmt = count_stmt.where(Task.priority == priority_enum)
        except ValueError:
            pass
    if related_type:
        count_stmt = count_stmt.where(Task.related_type == related_type)
    if related_id:
        count_stmt = count_stmt.where(Task.related_id == related_id)
    if overdue_only:
        count_stmt = count_stmt.where(
            and_(
                Task.due_date < now,
                Task.status.in_([TaskStatus.PENDING, TaskStatus.IN_PROGRESS])
            )
        )
    if due_soon:
        cutoff = datetime.utcnow() + timedelta(days=3)
        count_stmt = count_stmt.where(
            and_(
                Task.due_date <= cutoff,
                Task.due_date >= datetime.utcnow(),
                Task.status.in_([TaskStatus.PENDING, TaskStatus.IN_PROGRESS])
            )
        )
    total = (await db.execute(count_stmt)).scalar()

    total_pages = (total + per_page - 1) // per_page

    # Summary counts
    summary_stmt = select(
        func.sum(case((Task.status == TaskStatus.PENDING, 1), else_=0)).label("pending"),
        func.sum(case((Task.status == TaskStatus.IN_PROGRESS, 1), else_=0)).label("in_progress"),
        func.sum(case((Task.status == TaskStatus.DONE, 1), else_=0)).label("done"),
        func.sum(case((and_(Task.due_date < now, Task.status.in_([TaskStatus.PENDING, TaskStatus.IN_PROGRESS])), 1), else_=0)).label("overdue"),
        func.sum(case((and_(Task.due_date <= now + timedelta(days=3), Task.due_date >= now, Task.status.in_([TaskStatus.PENDING, TaskStatus.IN_PROGRESS])), 1), else_=0)).label("due_soon"),
    )
    summary_result = await db.execute(summary_stmt)
    summary = summary_result.first()

    return templates.TemplateResponse(
        "tasks/list.html",
        {
            "request": request,
            "user": user,
            "tasks": tasks,
            "status_filter": status,
            "task_type_filter": task_type,
            "priority_filter": priority,
            "related_type_filter": related_type,
            "related_id_filter": related_id,
            "overdue_only": overdue_only,
            "due_soon": due_soon,
            "statuses": list(TaskStatus),
            "task_types": list(TaskType),
            "priorities": list(TaskPriority),
            "page": page,
            "total_pages": total_pages,
            "total": total,
            "per_page": per_page,
            "summary": summary,
        },
    )


@router.get("/{task_id}", response_class=HTMLResponse)
async def task_detail(
    request: Request,
    task_id: str,
    db=Depends(get_db),
    user=Depends(get_current_user),
):
    """Task detail page."""
    from apps.api.models.crm import TaskStatus

    stmt = select(Task).options(
        joinedload(Task.project).joinedload(Project.company),
        joinedload(Task.deal).joinedload(Deal.company),
    ).where(Task.task_id == task_id)

    result = await db.execute(stmt)
    task = result.scalars().unique().first()

    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    # Calculate days until due
    days_until_due = None
    is_overdue = False
    if task.due_date:
        delta = task.due_date - datetime.utcnow()
        days_until_due = delta.days
        is_overdue = delta.days < 0 and task.status in [TaskStatus.PENDING, TaskStatus.IN_PROGRESS]

    return templates.TemplateResponse(
        "tasks/detail.html",
        {
            "request": request,
            "user": user,
            "task": task,
            "statuses": list(TaskStatus),
            "task_types": list(TaskType),
            "priorities": list(TaskPriority),
            "days_until_due": days_until_due,
            "is_overdue": is_overdue,
        },
    )


@router.post("/{task_id}/update-status", response_class=HTMLResponse)
async def update_task_status(
    request: Request,
    task_id: str,
    status: str = Form(...),
    completed_at: Optional[str] = Form(None),
    db=Depends(get_db),
    user=Depends(get_current_user),
):
    """Update task status (HTMX)."""
    from apps.api.models.crm import TaskStatus

    stmt = select(Task).where(Task.task_id == task_id)
    result = await db.execute(stmt)
    task = result.scalars().first()

    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    try:
        new_status = TaskStatus(status)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid status")

    old_status = task.status
    task.status = new_status

    # If marking as done, set completed_at
    if new_status == TaskStatus.DONE and old_status != TaskStatus.DONE:
        if completed_at:
            task.completed_at = datetime.fromisoformat(completed_at)
        else:
            task.completed_at = datetime.utcnow()
    elif new_status != TaskStatus.DONE:
        task.completed_at = None

    await db.commit()
    await db.refresh(task)

    # Return updated status badge
    return templates.TemplateResponse(
        "tasks/_status_badge.html",
        {"request": request, "task": task},
    )


@router.post("/{task_id}/delete", response_class=HTMLResponse)
async def delete_task(
    request: Request,
    task_id: str,
    db=Depends(get_db),
    user=Depends(get_current_user),
):
    """Delete a task."""
    stmt = select(Task).where(Task.task_id == task_id)
    result = await db.execute(stmt)
    task = result.scalars().first()

    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    await db.delete(task)
    await db.commit()

    # Return empty (for HTMX removal)
    return HTMLResponse("")


@router.get("/create", response_class=HTMLResponse)
async def create_task_form(
    request: Request,
    related_type: Optional[str] = Query(None),
    related_id: Optional[str] = Query(None),
    db=Depends(get_db),
    user=Depends(get_current_user),
):
    """Show create task form."""
    related_entity = None

    if related_type and related_id:
        if related_type == "project":
            stmt = select(Project).options(joinedload(Project.company)).where(Project.project_id == related_id)
            result = await db.execute(stmt)
            related_entity = result.scalars().unique().first()
        elif related_type == "deal":
            stmt = select(Deal).options(joinedload(Deal.company)).where(Deal.deal_id == related_id)
            result = await db.execute(stmt)
            related_entity = result.scalars().unique().first()
        elif related_type == "company":
            stmt = select(Company).where(Company.company_id == related_id)
            result = await db.execute(stmt)
            related_entity = result.scalars().first()

    return templates.TemplateResponse(
        "tasks/create.html",
        {
            "request": request,
            "user": user,
            "related_type": related_type,
            "related_id": related_id,
            "related_entity": related_entity,
            "task_types": list(TaskType),
            "priorities": list(TaskPriority),
        },
    )


@router.post("/create", response_class=HTMLResponse)
async def create_task(
    request: Request,
    title: str = Form(...),
    description: Optional[str] = Form(None),
    task_type: str = Form(TaskType.MANUAL.value),
    priority: str = Form(TaskPriority.MEDIUM.value),
    due_date: Optional[str] = Form(None),
    related_type: Optional[str] = Form(None),
    related_id: Optional[str] = Form(None),
    db=Depends(get_db),
    user=Depends(get_current_user),
):
    """Create a new task."""
    try:
        type_enum = TaskType(task_type)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid task type")

    try:
        priority_enum = TaskPriority(priority)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid priority")

    parsed_due = datetime.fromisoformat(due_date) if due_date else None

    task = Task(
        task_id=str(uuid4()),
        title=title,
        description=description,
        task_type=type_enum,
        priority=priority_enum,
        due_date=parsed_due,
        related_type=related_type,
        related_id=related_id,
        status=TaskStatus.PENDING,
    )

    db.add(task)
    await db.commit()
    await db.refresh(task)

    # Redirect to task detail or list
    if related_type and related_id:
        return RedirectResponse(url=f"/{related_type}s/{related_id}", status_code=303)
    return RedirectResponse(url=f"/tasks/{task.task_id}", status_code=303)