"""Scraping tasks for extracting emails from URLs."""

import re
import logging
from typing import List, Tuple

import requests
from bs4 import BeautifulSoup
from celery import Task

from app.core.celery import celery_app
from app.core.config import settings
from app.models.database import SessionLocal
from app.models.models import ExtractionTask, Email

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

EMAIL_REGEX = re.compile(
    r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}",
    re.IGNORECASE
)


class CallbackTask(Task):
    """Base task with error handling and database session management."""

    def on_failure(self, exc, task_id, args, kwargs, einfo):
        """Handle task failure by updating task status."""
        from sqlalchemy.sql import func
        db = SessionLocal()
        try:
            task = db.query(ExtractionTask).filter(
                ExtractionTask.task_id == task_id
            ).first()
            if task:
                task.status = "failed"
                task.error_message = str(exc)[:500]
                task.updated_at = func.now()
                db.commit()
        except Exception as e:
            logger.error(f"Failed to update task status: {e}")
        finally:
            db.close()


def scrape_emails_from_url(url: str) -> Tuple[List[str], str]:
    """Scrape emails from a given URL."""
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                      "AppleWebKit/537.36 (KHTML, like Gecko) "
                      "Chrome/120.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.5",
    }

    try:
        response = requests.get(
            url,
            headers=headers,
            timeout=settings.http_timeout,
            allow_redirects=True
        )
        response.raise_for_status()

        soup = BeautifulSoup(response.content, "lxml")

        page_text = soup.get_text()
        html_text = str(soup)

        combined_text = page_text + " " + html_text

        emails = set(EMAIL_REGEX.findall(combined_text))

        cleaned_emails = []
        for email in emails:
            email = email.lower().strip()
            if validate_email_syntax(email):
                cleaned_emails.append(email)

        logger.info(f"Found {len(cleaned_emails)} unique emails from {url}")
        return cleaned_emails, ""

    except requests.exceptions.Timeout:
        return [], f"Request timeout after {settings.http_timeout}s"
    except requests.exceptions.ConnectionError:
        return [], "Connection error: Unable to reach the URL"
    except requests.exceptions.HTTPError as e:
        return [], f"HTTP error: {e.response.status_code}"
    except requests.exceptions.RequestException as e:
        return [], f"Request failed: {str(e)}"
    except Exception as e:
        logger.error(f"Unexpected error during scraping: {str(e)}")
        return [], f"Scraping error: {str(e)}"


def validate_email_syntax(email: str) -> bool:
    """Validate basic email syntax."""
    parts = email.split("@")
    if len(parts) != 2:
        return False

    local, domain = parts

    if not local or not domain:
        return False

    if len(local) > 64 or len(domain) > 255:
        return False

    if ".." in email:
        return False

    if email.startswith(".") or email.endswith("."):
        return False

    return True


@celery_app.task(
    bind=True,
    base=CallbackTask,
    name="app.tasks.scraper.process_extraction"
)
def process_extraction(self, task_id: str):
    """Process email extraction from URL."""
    from sqlalchemy.sql import func
    from sqlalchemy.exc import IntegrityError

    db = SessionLocal()
    task = None
    try:
        task = db.query(ExtractionTask).filter(
            ExtractionTask.task_id == task_id
        ).first()

        if not task:
            logger.error(f"Task {task_id} not found in database")
            return {"status": "error", "message": "Task not found"}

        logger.info(f"Starting extraction for task {task_id} - URL: {task.url}")

        task.status = "processing"
        task.updated_at = func.now()
        db.commit()

        emails, error_msg = scrape_emails_from_url(task.url)
        logger.info(f"Scraping result for {task.url}: {len(emails)} emails, error: {error_msg}")

        if error_msg and not emails:
            task.status = "failed"
            task.error_message = error_msg
            task.updated_at = func.now()
            db.commit()
            return {"status": "failed", "message": error_msg}

        task.total_found = len(emails)
        task.updated_at = func.now()
        db.commit()

        valid_count = 0
        skipped_count = 0

        for email in emails:
            try:
                existing = db.query(Email).filter(Email.email == email).first()

                if not existing:
                    domain = email.split("@")[1]
                    new_email = Email(
                        email=email,
                        domain=domain,
                        source_url=task.url,
                        validated=True,
                        smtp_verified=False
                    )
                    db.add(new_email)
                    db.commit()
                    valid_count += 1
                    logger.debug(f"Inserted new email: {email}")
                else:
                    existing.source_url = task.url
                    db.commit()
                    skipped_count += 1
                    logger.debug(f"Email already exists: {email}")

            except IntegrityError as ie:
                db.rollback()
                existing = db.query(Email).filter(Email.email == email).first()
                if existing:
                    existing.source_url = task.url
                    db.commit()
                    skipped_count += 1
                    logger.debug(f"Email duplicate caught by constraint: {email}")
                else:
                    logger.warning(f"Failed to insert email {email}: {ie}")

        logger.info(f"Saved {valid_count} new emails, {skipped_count} duplicates skipped")

        if task.run_smtp_check and valid_count > 0:
            from app.tasks.validator import validate_email_batch
            validate_email_batch.delay(task_id)

        task.total_valid = valid_count + skipped_count
        task.status = "completed"
        task.error_message = None
        task.updated_at = func.now()
        db.commit()

        logger.info(
            f"Task {task_id} completed. Found: {task.total_found}, "
            f"Valid: {task.total_valid}"
        )

        return {
            "status": "completed",
            "found": task.total_found,
            "valid": task.total_valid
        }

    except Exception as e:
        logger.error(f"Error processing task {task_id}: {str(e)}")
        if task:
            try:
                task.status = "failed"
                task.error_message = str(e)[:500]
                task.updated_at = func.now()
                db.commit()
            except Exception as commit_error:
                logger.error(f"Failed to commit error: {commit_error}")
        raise
    finally:
        db.close()