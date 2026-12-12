from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import router
from app.core.config import settings
from app.services.store import cleanup_expired_jobs

logger = logging.getLogger("pagecraft.cleanup")


async def _cleanup_loop() -> None:
    while True:
        await asyncio.sleep(15 * 60)
        try:
            removed = await asyncio.to_thread(cleanup_expired_jobs)
            if removed:
                logger.info("Removed %s expired Pagecraft workspace(s).", removed)
        except Exception:
            logger.exception("Temporary workspace cleanup failed.")


@asynccontextmanager
async def lifespan(app: FastAPI):
    removed = cleanup_expired_jobs()
    if removed:
        logger.info("Removed %s expired Pagecraft workspace(s) at startup.", removed)
    cleanup_task = asyncio.create_task(_cleanup_loop())
    try:
        yield
    finally:
        cleanup_task.cancel()
        try:
            await cleanup_task
        except asyncio.CancelledError:
            pass


app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description="Create, arrange, and export PDFs from images, TXT, DOCX, PPTX, and existing PDF files.",
    docs_url="/docs",
    redoc_url=None,
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.frontend_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type"],
)
app.include_router(router, prefix="/api/v1")


@app.get("/", include_in_schema=False)
def root():
    return {"service": "Pagecraft API", "status": "ok", "health": "/health", "api": "/api/v1", "docs": "/docs"}


@app.get("/health", tags=["health"])
def health():
    return {"status": "ok", "service": "pagecraft-api"}
