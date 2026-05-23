"""Email validation tasks using DNS and SMTP verification."""

import logging
import time
from typing import Tuple, Optional

import dns.resolver
import smtplib
from celery import Task
from sqlalchemy.orm import Session

from app.core.celery import celery_app
from app.core.config import settings
from app.models.database import SessionLocal
from app.models.models import ExtractionTask, Email

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class ValidationCallbackTask(Task):
    """Base task for validation with error handling."""

    def on_failure(self, exc, task_id, args, kwargs, einfo):
        """Handle validation task failure."""
        db = SessionLocal()
        try:
            task = db.query(ExtractionTask).filter(
                ExtractionTask.task_id == args[0]
            ).first()
            if task:
                task.status = "failed"
                task.error_message = f"SMTP validation failed: {str(exc)[:450]}"
                from sqlalchemy.sql import func
                task.updated_at = func.now()
                db.commit()
        finally:
            db.close()


def check_mx_records(domain: str) -> Tuple[bool, Optional[str]]:
    """
    Check if domain has valid MX records.

    Args:
        domain: Domain name to check.

    Returns:
        Tuple of (has_mx, error_message).
    """
    try:
        mx_records = dns.resolver.resolve(domain, "MX")
        if mx_records:
            return True, None
        return False, "No MX records found"
    except dns.resolver.NXDOMAIN:
        return False, "Domain does not exist (NXDOMAIN)"
    except dns.resolver.NoAnswer:
        return False, "No MX records found"
    except dns.resolver.Timeout:
        return False, "DNS query timeout"
    except Exception as e:
        logger.warning(f"MX check failed for {domain}: {str(e)}")
        return False, f"DNS error: {str(e)}"


def simulate_smtp_handshake(email: str, domain: str) -> Tuple[bool, Optional[str]]:
    """
    Simulate SMTP handshake to verify email existence.

    Does not send any email, just checks if the server accepts the address.

    Args:
        email: Email address to verify.
        domain: Domain part of the email.

    Returns:
        Tuple of (is_valid, error_message).
    """
    try:
        mx_records = dns.resolver.resolve(domain, "MX")
        mx_host = str(mx_records[0].exchange).rstrip(".")

        smtp = smtplib.SMTP(timeout=settings.smtp_timeout)
        smtp.connect(mx_host)

        smtp.helo("mail.scraper.local")
        smtp.mail("verify@scraper.local")

        code, message = smtp.rcpt(email)
        smtp.quit()

        if code == 250:
            return True, None
        elif code == 550:
            return False, "Mailbox does not exist"
        else:
            return False, f"SMTP response: {code} {message.decode() if isinstance(message, bytes) else message}"

    except smtplib.SMTPConnectError:
        return False, "SMTP connection failed"
    except smtplib.SMTPServerDisconnected:
        return False, "SMTP server disconnected"
    except smtplib.SMTPTimeout:
        return False, f"SMTP timeout after {settings.smtp_timeout}s"
    except smtplib.SMTPException as e:
        return False, f"SMTP error: {str(e)}"
    except Exception as e:
        logger.warning(f"SMTP validation error for {email}: {str(e)}")
        return False, f"Validation error: {str(e)}"


def validate_email_address(email: str) -> dict:
    """
    Validate an email address through all checks.

    Args:
        email: Email address to validate.

    Returns:
        Dictionary with validation results.
    """
    domain = email.split("@")[1]

    mx_valid, mx_error = check_mx_records(domain)
    if not mx_valid:
        return {
            "email": email,
            "valid": False,
            "mx_valid": False,
            "smtp_valid": False,
            "error": mx_error
        }

    smtp_valid, smtp_error = simulate_smtp_handshake(email, domain)

    return {
        "email": email,
        "valid": smtp_valid,
        "mx_valid": True,
        "smtp_valid": smtp_valid,
        "error": smtp_error
    }


@celery_app.task(
    bind=True,
    base=ValidationCallbackTask,
    name="app.tasks.validator.validate_email_batch"
)
def validate_email_batch(self, task_id: str):
    """
    Validate all emails for a task using SMTP verification.

    Args:
        task_id: The unique task identifier.
    """
    db = SessionLocal()
    try:
        task = db.query(ExtractionTask).filter(
            ExtractionTask.task_id == task_id
        ).first()

        if not task:
            logger.error(f"Task {task_id} not found")
            return {"status": "error", "message": "Task not found"}

        if not task.run_smtp_check:
            logger.info(f"SMTP check disabled for task {task_id}")
            return {"status": "skipped", "message": "SMTP check disabled"}

        emails = db.query(Email).filter(
            Email.source_url == task.url,
            Email.validated == True
        ).all()

        if not emails:
            logger.info(f"No emails to validate for task {task_id}")
            return {"status": "completed", "validated": 0}

        logger.info(f"Starting SMTP validation for {len(emails)} emails")

        validated_count = 0

        for email_record in emails:
            for attempt in range(settings.max_retries):
                try:
                    result = validate_email_address(email_record.email)

                    email_record.smtp_verified = result["smtp_valid"]

                    if result["smtp_valid"]:
                        validated_count += 1

                    logger.debug(f"Validated {email_record.email}: {result}")
                    break

                except Exception as e:
                    logger.warning(
                        f"Attempt {attempt + 1} failed for {email_record.email}: "
                        f"{str(e)}"
                    )
                    if attempt < settings.max_retries - 1:
                        wait_time = (2 ** attempt) * 0.5
                        time.sleep(wait_time)
                    else:
                        logger.error(
                            f"All attempts failed for {email_record.email}"
                        )

            time.sleep(0.5)

        task.total_valid = validated_count
        from sqlalchemy.sql import func
        task.updated_at = func.now()
        db.commit()

        logger.info(
            f"Validation completed for task {task_id}: "
            f"{validated_count}/{len(emails)} valid"
        )

        return {
            "status": "completed",
            "total": len(emails),
            "validated": validated_count
        }

    except Exception as e:
        logger.error(f"Validation error for task {task_id}: {str(e)}")
        raise
    finally:
        db.close()