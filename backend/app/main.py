from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import maintenance_router, router
from app.core.config import settings
from app.services.store import validate_storage_configuration

logger = logging.getLogger("pagecraft")


@asynccontextmanager
async def lifespan(app: FastAPI):
    validate_storage_configuration()
    logger.info(
        "Pagecraft starting: storage=%s ttl_minutes=%s",
        settings.storage_backend,
        settings.job_ttl_minutes,
    )
    yield


app = FastAPI(
    title=settings.app_name,
    version="1.2.0",
    description=(
        "Create, merge, trim, arrange, preview, and export PDFs from images, TXT, DOCX, PPTX, and existing PDFs. "
        "Workspaces are temporary and are deleted after export."
    ),
    docs_url="/docs",
    redoc_url=None,
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.frontend_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-Cleanup-Token"],
)
app.include_router(router, prefix="/api/v1")
app.include_router(maintenance_router, prefix="/api/v1")


@app.get("/", include_in_schema=False)
def root():
    return {
        "service": "Pagecraft API",
        "status": "ok",
        "health": "/health",
        "api": "/api/v1",
        "docs": "/docs",
        "storage": settings.storage_backend,
    }


@app.get("/health", tags=["health"])
def health():
    return {"status": "ok", "service": "pagecraft-api", "storage": settings.storage_backend}
