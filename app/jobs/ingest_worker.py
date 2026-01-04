"""
Ingestion Worker

Scheduled job to ingest data from all sources.
Runs every 5 minutes by default.
"""

import asyncio
from datetime import datetime, timedelta
from typing import Optional
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.constants import VendorSource
from app.models.database import Tenant, ExecutionSpanModel
from app.ingest.datadog import DatadogAdapter
from app.ingest.cloudwatch import CloudWatchAdapter
from app.normalize.flows import attach_flow_to_span
from app.infra.postgres import get_session
from app.infra.redis import FreshnessTracker

settings = get_settings()
logger = structlog.get_logger()


# =============================================================================
# INGESTION WORKER
# =============================================================================

class IngestionWorker:
    """
    Background worker for scheduled data ingestion.
    
    Per-tenant isolation:
    - Each tenant has its own queue
    - Each tenant has its own API budget
    - Each tenant has its own failure state
    """
    
    def __init__(self):
        self.running = False
        self.interval_seconds = settings.ingestion_interval_seconds
    
    async def start(self):
        """Start the ingestion worker loop."""
        self.running = True
        logger.info("ingestion_worker_started", interval=self.interval_seconds)
        
        while self.running:
            try:
                await self.run_cycle()
            except Exception as e:
                logger.error("ingestion_cycle_failed", error=str(e))
            
            await asyncio.sleep(self.interval_seconds)
    
    async def stop(self):
        """Stop the ingestion worker."""
        self.running = False
        logger.info("ingestion_worker_stopped")
    
    async def run_cycle(self):
        """Run one ingestion cycle for all tenants."""
        async with get_session() as session:
            # Get all active tenants
            stmt = select(Tenant).where(Tenant.is_active == True)
            result = await session.execute(stmt)
            tenants = result.scalars().all()
            
            for tenant in tenants:
                await self.ingest_for_tenant(session, tenant.id)
    
    async def ingest_for_tenant(
        self,
        session: AsyncSession,
        tenant_id: UUID,
    ):
        """Ingest data for a single tenant."""
        logger.info("tenant_ingestion_started", tenant_id=str(tenant_id))
        
        end_time = datetime.utcnow()
        start_time = end_time - timedelta(seconds=self.interval_seconds + 30)
        
        # Ingest from Datadog
        await self._ingest_datadog(session, tenant_id, start_time, end_time)
        
        # Ingest from CloudWatch
        await self._ingest_cloudwatch(session, tenant_id, start_time, end_time)
        
        logger.info("tenant_ingestion_completed", tenant_id=str(tenant_id))
    
    async def _ingest_datadog(
        self,
        session: AsyncSession,
        tenant_id: UUID,
        start_time: datetime,
        end_time: datetime,
    ):
        """Ingest spans from Datadog."""
        if not settings.datadog_api_key:
            return
        
        adapter = DatadogAdapter(tenant_id)
        
        try:
            span_count = 0
            
            async for span in adapter.ingest(start_time, end_time):
                # Attach flow with confidence scoring
                span = await attach_flow_to_span(session, span)
                
                # Persist span
                model = ExecutionSpanModel(
                    tenant_id=span.tenant_id,
                    id=span.id,
                    flow_id=span.flow_id,
                    trace_id=span.trace_id,
                    parent_span_id=span.parent_span_id,
                    vendor=span.vendor,
                    vendor_span_id=span.vendor_span_id,
                    service=span.service,
                    operation=span.operation,
                    start_time=span.start_time,
                    duration_ms=span.duration_ms,
                    status=span.status,
                    error_message=span.error_message,
                    confidence=span.confidence,
                )
                session.add(model)
                span_count += 1
                
                # Batch commit
                if span_count % 100 == 0:
                    await session.flush()
            
            await session.flush()
            
            logger.info(
                "datadog_ingestion_completed",
                tenant_id=str(tenant_id),
                span_count=span_count,
            )
            
        except Exception as e:
            logger.error(
                "datadog_ingestion_failed",
                tenant_id=str(tenant_id),
                error=str(e),
            )
        finally:
            await adapter.close()
    
    async def _ingest_cloudwatch(
        self,
        session: AsyncSession,
        tenant_id: UUID,
        start_time: datetime,
        end_time: datetime,
    ):
        """Ingest metrics from CloudWatch."""
        if not settings.aws_access_key_id:
            return
        
        adapter = CloudWatchAdapter(tenant_id)
        
        try:
            sample_count = 0
            
            async for sample in adapter.ingest(start_time, end_time):
                # Persist sample (implementation in adapter is placeholder)
                sample_count += 1
            
            logger.info(
                "cloudwatch_ingestion_completed",
                tenant_id=str(tenant_id),
                sample_count=sample_count,
            )
            
        except Exception as e:
            logger.error(
                "cloudwatch_ingestion_failed",
                tenant_id=str(tenant_id),
                error=str(e),
            )


# =============================================================================
# SINGLETON WORKER
# =============================================================================

_worker: Optional[IngestionWorker] = None


def get_ingestion_worker() -> IngestionWorker:
    """Get or create ingestion worker singleton."""
    global _worker
    if _worker is None:
        _worker = IngestionWorker()
    return _worker


async def start_ingestion_worker():
    """Start the ingestion worker as a background task."""
    worker = get_ingestion_worker()
    asyncio.create_task(worker.start())


async def stop_ingestion_worker():
    """Stop the ingestion worker."""
    global _worker
    if _worker:
        await _worker.stop()
