"""Main FastAPI application with authentication and rate limiting."""

import logging
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, Request, HTTPException, status, Depends
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader
from fastapi.openapi.utils import get_openapi
from slowapi import Limiter
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded

from app.core.config import settings
from app.models.database import engine, Base
from app.api.routers import extract

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


limiter = Limiter(key_func=get_remote_address)

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def verify_api_key(api_key: Optional[str] = Depends(api_key_header)) -> str:
    """Verify API key from header."""
    if api_key is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing X-API-Key header"
        )
    if api_key != settings.api_key:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid API key"
        )
    return api_key


async def rate_limit_handler(request: Request, exc: RateLimitExceeded):
    """Handle rate limit exceeded errors."""
    return JSONResponse(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        content={
            "detail": "Rate limit exceeded. Please try again later.",
            "retry_after": exc.detail
        }
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan handler for startup and shutdown."""
    logger.info("Starting application...")
    Base.metadata.create_all(bind=engine)
    logger.info("Database tables created")
    yield
    logger.info("Shutting down application...")


app = FastAPI(
    title="Email Scraping and Validation API",
    description="Scalable asynchronous API for extracting and validating emails from URLs",
    version="1.0.0",
    lifespan=lifespan
)


def custom_openapi():
    """Custom OpenAPI schema with security scheme."""
    if app.openapi_schema:
        return app.openapi_schema

    openapi_schema = get_openapi(
        title="Email Scraping and Validation API",
        version="1.0.0",
        description="API para extraer y validar emails de URLs\n\n## Autenticación\n\nTodas las peticiones requieren el header `X-API-Key`\n\n**API Key:** `dev-api-key-12345`",
        routes=app.routes,
    )

    openapi_schema["components"]["securitySchemes"] = {
        "ApiKeyHeader": {
            "type": "apiKey",
            "in": "header",
            "name": "X-API-Key"
        }
    }

    openapi_schema["security"] = [{"ApiKeyHeader": []}]

    app.openapi_schema = openapi_schema
    return app.openapi_schema


app.openapi = custom_openapi

app.state.limiter = limiter

app.add_exception_handler(RateLimitExceeded, rate_limit_handler)


@app.middleware("http")
async def api_key_auth(request: Request, call_next):
    """Validate API key from request headers."""
    if request.url.path in ["/docs", "/openapi.json", "/redoc"]:
        return await call_next(request)

    if request.url.path.startswith("/api"):
        api_key = request.headers.get("X-API-Key")

        if not api_key:
            return JSONResponse(
                status_code=status.HTTP_401_UNAUTHORIZED,
                content={"detail": "Missing X-API-Key header"}
            )

        if api_key != settings.api_key:
            return JSONResponse(
                status_code=status.HTTP_403_FORBIDDEN,
                content={"detail": "Invalid API key"}
            )

    response = await call_next(request)
    return response


@app.middleware("http")
@limiter.limit(f"{settings.rate_limit_per_minute}/minute")
async def rate_limit_middleware(request: Request, call_next):
    """Apply rate limiting to all API requests."""
    return await call_next(request)


@app.get("/")
def root():
    """Root endpoint with tutorial."""
    return {
        "name": "Email Scraping & Validation API",
        "version": "1.0.0",
        "status": "running",
        "endpoints": {
            "documentation": "/docs",
            "health": "/health",
            "extract": "POST /api/v1/extract",
            "results": "GET /api/v1/results/{task_id}",
            "emails": "GET /api/v1/emails",
            "tasks": "GET /api/v1/tasks"
        },
        "usage_guide": {
            "step_1": "Send POST to /api/v1/extract with body: {\"urls\": [\"https://example.com\"], \"run_smtp_check\": false}",
            "step_2": "Copy the task_id from response",
            "step_3": "Check status: GET /api/v1/results/{task_id}",
            "step_4": "View emails: GET /api/v1/emails"
        },
        "authentication": "Add header: X-API-Key: dev-api-key-12345",
        "rate_limit": "10 requests per minute"
    }


@app.get("/health")
def health_check():
    """Health check endpoint."""
    import redis
    from sqlalchemy import text
    from app.models.database import SessionLocal

    redis_ok = False
    db_ok = False

    try:
        r = redis.from_url(settings.redis_url)
        r.ping()
        redis_ok = True
    except Exception:
        pass

    try:
        db = SessionLocal()
        db.execute(text("SELECT 1"))
        db.close()
        db_ok = True
    except Exception:
        pass

    return {
        "status": "healthy" if (redis_ok and db_ok) else "degraded",
        "api": "ok",
        "redis": "ok" if redis_ok else "error",
        "database": "ok" if db_ok else "error"
    }


app.include_router(extract.router)