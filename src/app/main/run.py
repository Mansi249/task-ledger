import logging
import os

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.inbound.http.v1 import auth, tasks, ledger, workspaces
from app.outbound.persistence_sqla.database import get_db


load_dotenv()

logger = logging.getLogger(__name__)

app = FastAPI(
    title="Enterprise Task Management & Ledger API",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

# Allow only explicitly configured frontend origins.
default_cors_origins = (
    "http://localhost:3000,"
    "http://127.0.0.1:3000,"
    "http://localhost:5173,"
    "http://127.0.0.1:5173"
)

cors_origins_setting = os.getenv(
    "CORS_ALLOWED_ORIGINS",
    default_cors_origins,
)

cors_allowed_origins = [
    origin.strip()
    for origin in cors_origins_setting.split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_allowed_origins,
    allow_credentials=True,
    allow_methods=[
        "GET",
        "POST",
        "PUT",
        "PATCH",
        "DELETE",
    ],
    allow_headers=[
        "Accept",
        "Authorization",
        "Content-Type",
        "X-Idempotency-Key",
    ],
)


# Register API routers.
app.include_router(auth.router, prefix="/api/v1")
app.include_router(workspaces.router, prefix="/api/v1")
app.include_router(tasks.router, prefix="/api/v1")
app.include_router(ledger.router, prefix="/api/v1")


@app.exception_handler(OperationalError)
async def handle_database_operational_error(
    request: Request,
    exc: OperationalError,
):
    """Return a generic service-unavailable response for DB errors."""

    logger.error(
        "Database operational error while handling %s %s (%s)",
        request.method,
        request.url.path,
        type(exc.orig).__name__,
    )

    return JSONResponse(
        status_code=503,
        content={
            "detail": "Database temporarily unavailable. Please retry."
        },
        headers={"Retry-After": "1"},
    )


@app.get("/health/live", tags=["Health"])
def liveness_check():
    """
    Check whether the application process is responding.

    This endpoint deliberately does not depend on PostgreSQL.
    """
    return {"status": "alive"}


@app.get("/health/ready", tags=["Health"])
def readiness_check(
    request: Request,
    db: Session = Depends(get_db),
):
    """
    Check whether the application can execute a database query.
    """
    try:
        db.execute(text("SELECT 1")).scalar_one()
    except SQLAlchemyError as exc:
        logger.warning(
            "Readiness check failed for %s (%s)",
            request.url.path,
            type(exc).__name__,
        )

        return JSONResponse(
            status_code=503,
            content={
                "status": "not_ready",
                "database": "unavailable",
            },
            headers={"Retry-After": "1"},
        )

    return {
        "status": "ready",
        "database": "available",
    }


@app.get("/")
def root():
    """Return basic service information."""
    return {
        "status": "running",
        "service": "task-ledger-backend",
        "architecture": "Clean Architecture / CQRS",
    }