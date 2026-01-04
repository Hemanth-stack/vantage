"""
Compaction Job

Runs every 6 hours to:
- Aggregate raw spans into ExecutionPathBundles
- Attribute costs to flows
- Delete raw spans older than 48 hours

This is mandatory for data hygiene.
You sell ANSWERS, not telemetry.
"""

import asyncio
from datetime import datetime, timedelta
from typing import Optional
from uuid import UUID

import structlog
from sqlalchemy import select, delete, distinct
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.constants import Environment
from app.models.database import (
    Tenant,
    ExecutionSpanModel,
    ExecutionFlowModel,
    ResourceCostSampleModel,
)
from app.attribution.cost import (
    attribute_costs,
    save_attributions,
    create_execution_bundle,
    save_bundle,
)
from app.infra.postgres import get_session

settings = get_settings()
logger = structlog.get_logger()


# =============================================================================
# COMPACTION JOB
# =============================================================================

class CompactionJob:
    """
    Background job for data compaction.
    
    Schedule: Every 6 hours
    
    Actions:
    1. Aggregate spans into bundles (5-minute windows)
    2. Attribute costs to flows
    3. Delete raw spans older than retention period
    4. Delete raw cost samples older than retention period
    """
    
    WINDOW_SIZE_MINUTES = 5  # Bundle aggregation window
    
    def __init__(self):
        self.running = False
        self.interval_hours = settings.compaction_interval_hours
        self.span_retention_hours = settings.raw_span_retention_hours
    
    async def start(self):
        """Start the compaction job loop."""
        self.running = True
        logger.info(
            "compaction_job_started",
            interval_hours=self.interval_hours,
        )
        
        while self.running:
            try:
                await self.run()
            except Exception as e:
                logger.error("compaction_failed", error=str(e))
            
            await asyncio.sleep(self.interval_hours * 3600)
    
    async def stop(self):
        """Stop the compaction job."""
        self.running = False
        logger.info("compaction_job_stopped")
    
    async def run(self):
        """Run one compaction cycle."""
        logger.info("compaction_cycle_started")
        
        async with get_session() as session:
            # Get all active tenants
            stmt = select(Tenant).where(Tenant.is_active == True)
            result = await session.execute(stmt)
            tenants = result.scalars().all()
            
            for tenant in tenants:
                await self._compact_tenant(session, tenant.id)
            
            await session.commit()
        
        logger.info("compaction_cycle_completed")
    
    async def _compact_tenant(
        self,
        session: AsyncSession,
        tenant_id: UUID,
    ):
        """Compact data for a single tenant."""
        logger.info("tenant_compaction_started", tenant_id=str(tenant_id))
        
        # 1. Get time windows to compact (spans older than 1 hour but newer than retention)
        now = datetime.utcnow()
        compact_before = now - timedelta(hours=1)
        retention_cutoff = now - timedelta(hours=self.span_retention_hours)
        
        # 2. Get distinct flows with uncompacted spans
        flow_stmt = select(distinct(ExecutionSpanModel.flow_id)).where(
            ExecutionSpanModel.tenant_id == tenant_id,
            ExecutionSpanModel.flow_id.isnot(None),
            ExecutionSpanModel.start_time >= retention_cutoff,
            ExecutionSpanModel.start_time < compact_before,
        )
        flow_result = await session.execute(flow_stmt)
        flow_ids = [row[0] for row in flow_result.all()]
        
        # 3. For each flow, create bundles for 5-minute windows
        for flow_id in flow_ids:
            await self._create_bundles_for_flow(
                session,
                tenant_id,
                flow_id,
                retention_cutoff,
                compact_before,
            )
        
        # 4. Attribute costs
        await self._attribute_costs_for_window(
            session,
            tenant_id,
            retention_cutoff,
            compact_before,
        )
        
        # 5. Delete old raw spans
        await self._cleanup_old_spans(session, tenant_id, retention_cutoff)
        
        # 6. Delete old cost samples
        await self._cleanup_old_cost_samples(session, tenant_id, retention_cutoff)
        
        logger.info("tenant_compaction_completed", tenant_id=str(tenant_id))
    
    async def _create_bundles_for_flow(
        self,
        session: AsyncSession,
        tenant_id: UUID,
        flow_id: UUID,
        start: datetime,
        end: datetime,
    ):
        """Create execution bundles for a flow."""
        # Generate 5-minute windows
        current = start.replace(minute=(start.minute // 5) * 5, second=0, microsecond=0)
        
        while current < end:
            window_end = current + timedelta(minutes=self.WINDOW_SIZE_MINUTES)
            
            bundle = await create_execution_bundle(
                session,
                tenant_id,
                flow_id,
                current,
                window_end,
                Environment.PRODUCTION,
            )
            
            if bundle:
                await save_bundle(session, bundle)
            
            current = window_end
    
    async def _attribute_costs_for_window(
        self,
        session: AsyncSession,
        tenant_id: UUID,
        start: datetime,
        end: datetime,
    ):
        """Attribute costs for a time window."""
        # Generate 5-minute windows
        current = start.replace(minute=(start.minute // 5) * 5, second=0, microsecond=0)
        
        while current < end:
            window_end = current + timedelta(minutes=self.WINDOW_SIZE_MINUTES)
            
            attributions = await attribute_costs(
                session,
                tenant_id,
                current,
                window_end,
            )
            
            if attributions:
                await save_attributions(session, attributions)
            
            current = window_end
    
    async def _cleanup_old_spans(
        self,
        session: AsyncSession,
        tenant_id: UUID,
        before: datetime,
    ):
        """Delete spans older than retention period."""
        stmt = delete(ExecutionSpanModel).where(
            ExecutionSpanModel.tenant_id == tenant_id,
            ExecutionSpanModel.created_at < before,
        )
        result = await session.execute(stmt)
        
        logger.info(
            "spans_cleaned_up",
            tenant_id=str(tenant_id),
            deleted_count=result.rowcount,
        )
    
    async def _cleanup_old_cost_samples(
        self,
        session: AsyncSession,
        tenant_id: UUID,
        before: datetime,
    ):
        """Delete cost samples older than retention period."""
        stmt = delete(ResourceCostSampleModel).where(
            ResourceCostSampleModel.tenant_id == tenant_id,
            ResourceCostSampleModel.created_at < before,
        )
        result = await session.execute(stmt)
        
        logger.info(
            "cost_samples_cleaned_up",
            tenant_id=str(tenant_id),
            deleted_count=result.rowcount,
        )


# =============================================================================
# SINGLETON JOB
# =============================================================================

_job: Optional[CompactionJob] = None


def get_compaction_job() -> CompactionJob:
    """Get or create compaction job singleton."""
    global _job
    if _job is None:
        _job = CompactionJob()
    return _job


async def start_compaction_job():
    """Start the compaction job as a background task."""
    job = get_compaction_job()
    asyncio.create_task(job.start())


async def stop_compaction_job():
    """Stop the compaction job."""
    global _job
    if _job:
        await _job.stop()


async def run_compaction_now():
    """Manually trigger compaction (for testing/debugging)."""
    job = get_compaction_job()
    await job.run()
