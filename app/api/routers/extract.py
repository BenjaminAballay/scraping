"""API endpoints for email extraction and retrieval."""

import uuid
from typing import List, Optional
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, HttpUrl
from sqlalchemy.orm import Session
from sqlalchemy import desc

from app.models.database import get_db
from app.models.models import ExtractionTask, Email

router = APIRouter(prefix="/api/v1", tags=["extraction"])


class ExtractionRequest(BaseModel):
    """Request model for starting an extraction task."""

    urls: List[str]
    run_smtp_check: bool = False


class ExtractionResponse(BaseModel):
    """Response model for extraction task creation."""

    task_id: str
    status: str
    url: str
    message: str


class TaskStatusResponse(BaseModel):
    """Response model for task status."""

    task_id: str
    url: str
    status: str
    total_found: int
    total_valid: int
    run_smtp_check: bool
    error_message: Optional[str]
    created_at: datetime
    updated_at: Optional[datetime]


class EmailResponse(BaseModel):
    """Response model for email data."""

    id: int
    email: str
    domain: str
    source_url: str
    validated: bool
    smtp_verified: bool
    created_at: datetime


class EmailListResponse(BaseModel):
    """Response model for paginated email list."""

    emails: List[EmailResponse]
    total: int
    page: int
    page_size: int
    pages: int


@router.post("/extract", response_model=List[ExtractionResponse])
def start_extraction(
    request: ExtractionRequest,
    db: Session = Depends(get_db)
):
    """
    Start an email extraction task for the provided URLs.

    This endpoint accepts a list of URLs and creates a Celery task
    to scrape emails from each URL.

    Args:
        request: ExtractionRequest containing URLs and options.

    Returns:
        List of ExtractionResponse with task IDs and status.
    """
    if not request.urls:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least one URL is required"
        )

    responses = []

    for url in request.urls:
        try:
            HttpUrl(url)
        except Exception:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid URL format: {url}"
            )

        task_id = str(uuid.uuid4())

        task = ExtractionTask(
            task_id=task_id,
            url=url,
            status="pending",
            run_smtp_check=request.run_smtp_check,
            total_found=0,
            total_valid=0
        )
        db.add(task)
        db.commit()

        from app.tasks.scraper import process_extraction
        process_extraction.delay(task_id)

        responses.append(ExtractionResponse(
            task_id=task_id,
            status="pending",
            url=url,
            message="Task created successfully"
        ))

    return responses


@router.get("/results/{task_id}", response_model=TaskStatusResponse)
def get_task_status(
    task_id: str,
    db: Session = Depends(get_db)
):
    """
    Get the status and results of an extraction task.

    Args:
        task_id: The unique task identifier.

    Returns:
        TaskStatusResponse with current task status.
    """
    task = db.query(ExtractionTask).filter(
        ExtractionTask.task_id == task_id
    ).first()

    if not task:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Task {task_id} not found"
        )

    return TaskStatusResponse(
        task_id=task.task_id,
        url=task.url,
        status=task.status,
        total_found=task.total_found,
        total_valid=task.total_valid,
        run_smtp_check=task.run_smtp_check,
        error_message=task.error_message,
        created_at=task.created_at,
        updated_at=task.updated_at
    )


@router.get("/emails", response_model=EmailListResponse)
def list_emails(
    page: int = Query(1, ge=1, description="Page number"),
    page_size: int = Query(20, ge=1, le=100, description="Items per page"),
    domain: Optional[str] = Query(None, description="Filter by domain"),
    smtp_verified: Optional[bool] = Query(None, description="Filter by SMTP verification"),
    db: Session = Depends(get_db)
):
    """
    List all validated emails with pagination and optional filters.

    Args:
        page: Page number (starts at 1).
        page_size: Number of items per page.
        domain: Optional domain filter.
        smtp_verified: Optional SMTP verification filter.

    Returns:
        EmailListResponse with paginated email data.
    """
    query = db.query(Email)

    if domain:
        query = query.filter(Email.domain.ilike(f"%{domain}%"))

    if smtp_verified is not None:
        query = query.filter(Email.smtp_verified == smtp_verified)

    total = query.count()

    pages = (total + page_size - 1) // page_size

    emails = query.order_by(desc(Email.created_at)).offset(
        (page - 1) * page_size
    ).limit(page_size).all()

    return EmailListResponse(
        emails=[
            EmailResponse(
                id=e.id,
                email=e.email,
                domain=e.domain,
                source_url=e.source_url,
                validated=e.validated,
                smtp_verified=e.smtp_verified,
                created_at=e.created_at
            )
            for e in emails
        ],
        total=total,
        page=page,
        page_size=page_size,
        pages=pages
    )


@router.get("/tasks", response_model=List[TaskStatusResponse])
def list_tasks(
    limit: int = Query(10, ge=1, le=100, description="Number of tasks to return"),
    status: Optional[str] = Query(None, description="Filter by status"),
    db: Session = Depends(get_db)
):
    """
    List recent extraction tasks.

    Args:
        limit: Maximum number of tasks to return.
        status: Optional status filter (pending, processing, completed, failed).

    Returns:
        List of TaskStatusResponse.
    """
    query = db.query(ExtractionTask).order_by(
        desc(ExtractionTask.created_at)
    )

    if status:
        query = query.filter(ExtractionTask.status == status)

    tasks = query.limit(limit).all()

    return [
        TaskStatusResponse(
            task_id=t.task_id,
            url=t.url,
            status=t.status,
            total_found=t.total_found,
            total_valid=t.total_valid,
            run_smtp_check=t.run_smtp_check,
            error_message=t.error_message,
            created_at=t.created_at,
            updated_at=t.updated_at
        )
        for t in tasks
    ]