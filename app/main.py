"""
Vantage - Cost Intelligence Platform

Main FastAPI application entry point.
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
import structlog

from app.core.config import get_settings
from app.infra.postgres import init_db, close_db
from app.infra.redis import init_redis, close_redis
from app.jobs.ingest_worker import start_ingestion_worker, stop_ingestion_worker
from app.jobs.compaction import start_compaction_job, stop_compaction_job
from app.api.routes import (
    tenants_router,
    flows_router,
    incidents_router,
    costs_router,
    webhooks_router,
)

settings = get_settings()
logger = structlog.get_logger()


# =============================================================================
# LIFESPAN
# =============================================================================

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan handler."""
    # Startup
    logger.info("starting_application", environment=settings.environment)
    
    # Initialize infrastructure
    await init_db()
    await init_redis()
    logger.info("infrastructure_initialized")
    
    # Start background jobs
    if settings.environment != "test":
        await start_ingestion_worker()
        await start_compaction_job()
        logger.info("background_jobs_started")
    
    yield
    
    # Shutdown
    logger.info("shutting_down_application")
    
    # Stop background jobs
    await stop_ingestion_worker()
    await stop_compaction_job()
    
    # Close infrastructure
    await close_redis()
    await close_db()
    
    logger.info("application_stopped")


# =============================================================================
# APPLICATION
# =============================================================================

app = FastAPI(
    title="Vantage",
    description="Cost Intelligence Platform - Know what your code actually costs",
    version="0.1.0",
    lifespan=lifespan,
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Configure properly in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# =============================================================================
# ROUTES
# =============================================================================

app.include_router(tenants_router, prefix=settings.api_prefix)
app.include_router(flows_router, prefix=settings.api_prefix)
app.include_router(incidents_router, prefix=settings.api_prefix)
app.include_router(costs_router, prefix=settings.api_prefix)
app.include_router(webhooks_router, prefix=settings.api_prefix)


# =============================================================================
# HEALTH CHECKS
# =============================================================================

@app.get("/health")
async def health():
    """Health check endpoint."""
    return {"status": "healthy"}


@app.get("/ready")
async def ready():
    """Readiness check endpoint."""
    # Could add DB/Redis checks here
    return {"status": "ready"}


@app.get("/")
async def root():
    """Root endpoint with API info."""
    return {
        "name": "Vantage",
        "version": "0.1.0",
        "description": "Cost Intelligence Platform",
        "docs": "/docs",
    }
