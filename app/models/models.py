"""Database models for email scraping and validation."""

from datetime import datetime
from typing import Optional

from sqlalchemy import Column, Integer, String, DateTime, Boolean, Index
from sqlalchemy.sql import func

from app.models.database import Base


class ExtractionTask(Base):
    """Model representing an email extraction task."""

    __tablename__ = "extraction_tasks"

    id = Column(Integer, primary_key=True, index=True)
    task_id = Column(String(100), unique=True, nullable=False, index=True)
    url = Column(String(500), nullable=False)
    status = Column(
        String(20),
        default="pending",
        nullable=False
    )
    run_smtp_check = Column(Boolean, default=False)
    total_found = Column(Integer, default=0)
    total_valid = Column(Integer, default=0)
    error_message = Column(String(500), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now(), server_default=func.now())

    __table_args__ = (
        Index("idx_task_status", "status"),
        Index("idx_task_created", "created_at"),
    )


class Email(Base):
    """Model representing a validated email address."""

    __tablename__ = "emails"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(255), unique=True, nullable=False, index=True)
    domain = Column(String(255), nullable=False, index=True)
    source_url = Column(String(500), nullable=False)
    validated = Column(Boolean, default=False)
    smtp_verified = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        Index("idx_email_domain", "domain"),
        Index("idx_email_created", "created_at"),
    )