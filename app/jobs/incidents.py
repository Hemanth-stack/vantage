"""
Incident Detection

Simple, deterministic spike detection.
No ML. No seasonality. Just truth.
"""

from datetime import datetime, timedelta
from typing import Optional
from uuid import UUID

import structlog
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.schemas import IncidentWindow
from app.core.constants import IncidentThresholds
from app.models.database import (
    ExecutionPathBundleModel,
    IncidentWindowModel,
)
from app.attribution.changes import correlate_changes, save_suspects

logger = structlog.get_logger()


# =============================================================================
# INCIDENT DETECTION
# =============================================================================

async def detect_incidents(
    session: AsyncSession,
    tenant_id: UUID,
    lookback_minutes: int = 60,
) -> list[IncidentWindow]:
    """
    Detect incidents from execution bundles.
    
    Simple, deterministic:
    - Calculate rolling baseline
    - Detect spikes above threshold
    - Create incident windows
    """
    now = datetime.utcnow()
    lookback = now - timedelta(minutes=lookback_minutes)
    baseline_lookback = now - timedelta(minutes=IncidentThresholds.BASELINE_WINDOW_MINUTES)
    
    # Get recent bundles
    stmt = select(ExecutionPathBundleModel).where(
        ExecutionPathBundleModel.tenant_id == tenant_id,
        ExecutionPathBundleModel.time_window_start >= lookback,
    ).order_by(ExecutionPathBundleModel.time_window_start)
    
    result = await session.execute(stmt)
    bundles = result.scalars().all()
    
    if len(bundles) < IncidentThresholds.MIN_SAMPLE_SIZE:
        return []
    
    # Calculate baselines
    baseline_bundles = [b for b in bundles if b.time_window_start < baseline_lookback]
    
    if not baseline_bundles:
        return []
    
    baseline_error_rate = sum(b.error_rate for b in baseline_bundles) / len(baseline_bundles)
    baseline_latency = sum(b.p95_latency_ms for b in baseline_bundles) / len(baseline_bundles)
    
    # Detect spikes
    incidents = []
    recent_bundles = [b for b in bundles if b.time_window_start >= baseline_lookback]
    
    for bundle in recent_bundles:
        is_incident = False
        error_spike = None
        latency_spike = None
        
        # Check error rate spike
        if baseline_error_rate > 0:
            error_ratio = bundle.error_rate / baseline_error_rate
            if error_ratio >= IncidentThresholds.SPIKE_MULTIPLIER:
                is_incident = True
                error_spike = bundle.error_rate
        
        # Check latency spike
        if baseline_latency > 0:
            latency_ratio = bundle.p95_latency_ms / baseline_latency
            if latency_ratio >= IncidentThresholds.SPIKE_MULTIPLIER:
                is_incident = True
                latency_spike = bundle.p95_latency_ms
        
        if is_incident:
            incident = IncidentWindow(
                tenant_id=tenant_id,
                start_time=bundle.time_window_start,
                end_time=bundle.time_window_end,
                duration_minutes=(bundle.time_window_end - bundle.time_window_start).total_seconds() / 60,
                affected_services=bundle.top_contributors,
                affected_flows=[bundle.flow_id],
                error_rate_spike=error_spike,
                latency_spike_ms=latency_spike,
                baseline_error_rate=baseline_error_rate,
                baseline_latency_ms=baseline_latency,
                estimated_cost_impact=bundle.estimated_cost,
            )
            incidents.append(incident)
    
    return incidents


async def save_incident(
    session: AsyncSession,
    incident: IncidentWindow,
) -> None:
    """Persist incident to database."""
    model = IncidentWindowModel(
        tenant_id=incident.tenant_id,
        incident_id=incident.incident_id,
        start_time=incident.start_time,
        end_time=incident.end_time,
        duration_minutes=incident.duration_minutes,
        affected_services=incident.affected_services,
        affected_flows=incident.affected_flows,
        error_rate_spike=incident.error_rate_spike,
        latency_spike_ms=incident.latency_spike_ms,
        baseline_error_rate=incident.baseline_error_rate,
        baseline_latency_ms=incident.baseline_latency_ms,
        estimated_cost_impact=incident.estimated_cost_impact,
        is_resolved=incident.is_resolved,
    )
    session.add(model)
    await session.flush()


async def detect_and_correlate(
    session: AsyncSession,
    tenant_id: UUID,
) -> list[IncidentWindow]:
    """
    Detect incidents and correlate to changes.
    
    Full pipeline:
    1. Detect incidents
    2. For each incident, find suspect changes
    3. Persist everything
    """
    incidents = await detect_incidents(session, tenant_id)
    
    for incident in incidents:
        # Save incident
        await save_incident(session, incident)
        
        # Correlate to changes
        suspects = await correlate_changes(session, incident)
        
        if suspects:
            await save_suspects(session, suspects)
            logger.info(
                "incident_correlated",
                incident_id=str(incident.incident_id),
                suspect_count=len(suspects),
            )
    
    return incidents
