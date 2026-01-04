"""
Cost Attribution Engine

This is where infra → behavior.
THE MONEY.
"""

from datetime import datetime
from typing import Optional
from uuid import UUID

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.schemas import (
    ExecutionSpan,
    ResourceCostSample,
    CostAttribution,
    ExecutionPathBundle,
)
from app.core.constants import Environment
from app.models.database import (
    ExecutionSpanModel,
    ResourceCostSampleModel,
    CostAttributionModel,
    ExecutionPathBundleModel,
)
from app.normalize.flows import aggregate_confidence


# =============================================================================
# PRICING (Simplified for V1)
# =============================================================================

class PricingModel:
    """
    Simple pricing model for cost estimation.
    
    These are approximate AWS prices.
    We match RELATIVE DELTAS, not exact billing.
    """
    
    # Price per unit (USD)
    CPU_PER_VCPU_HOUR = 0.0416  # ~t3.medium equivalent
    MEMORY_PER_GB_HOUR = 0.0052  # ~t3.medium equivalent
    NETWORK_PER_GB = 0.09  # AWS data transfer
    
    @classmethod
    def estimate(
        cls,
        cpu_ms: float,
        memory_mb_ms: float,
        network_bytes: float,
    ) -> float:
        """
        Estimate cost from resource metrics.
        
        Args:
            cpu_ms: CPU milliseconds
            memory_mb_ms: Memory MB-milliseconds
            network_bytes: Network bytes transferred
        
        Returns:
            Estimated cost in USD
        """
        # Convert to hourly units
        cpu_hours = cpu_ms / (1000 * 60 * 60)
        memory_gb_hours = memory_mb_ms / (1024 * 1000 * 60 * 60)
        network_gb = network_bytes / (1024 * 1024 * 1024)
        
        return (
            cpu_hours * cls.CPU_PER_VCPU_HOUR +
            memory_gb_hours * cls.MEMORY_PER_GB_HOUR +
            network_gb * cls.NETWORK_PER_GB
        )


# =============================================================================
# COST ATTRIBUTION
# =============================================================================

async def attribute_costs(
    session: AsyncSession,
    tenant_id: UUID,
    time_window_start: datetime,
    time_window_end: datetime,
) -> list[CostAttribution]:
    """
    Attribute resource costs to execution flows.
    
    Core Formula:
    - Get all spans in time window
    - Get all resource costs in time window
    - Weight costs by span duration
    - Aggregate by flow
    """
    # Get resource costs
    cost_stmt = select(ResourceCostSampleModel).where(
        ResourceCostSampleModel.tenant_id == tenant_id,
        ResourceCostSampleModel.timestamp >= time_window_start,
        ResourceCostSampleModel.timestamp < time_window_end,
    )
    cost_result = await session.execute(cost_stmt)
    cost_samples = cost_result.scalars().all()
    
    # Calculate total resource cost
    total_cost = sum(s.estimated_cost for s in cost_samples)
    
    if total_cost == 0:
        # No costs to attribute
        return []
    
    # Get execution spans
    span_stmt = select(ExecutionSpanModel).where(
        ExecutionSpanModel.tenant_id == tenant_id,
        ExecutionSpanModel.start_time >= time_window_start,
        ExecutionSpanModel.start_time < time_window_end,
        ExecutionSpanModel.flow_id.isnot(None),
    )
    span_result = await session.execute(span_stmt)
    spans = span_result.scalars().all()
    
    if not spans:
        return []
    
    # Calculate total span time
    total_span_time = sum(s.duration_ms for s in spans)
    
    if total_span_time == 0:
        return []
    
    # Group spans by flow
    flow_spans: dict[UUID, list] = {}
    for span in spans:
        if span.flow_id not in flow_spans:
            flow_spans[span.flow_id] = []
        flow_spans[span.flow_id].append(span)
    
    # Attribute costs to flows
    attributions = []
    
    for flow_id, flow_span_list in flow_spans.items():
        flow_time = sum(s.duration_ms for s in flow_span_list)
        weight = flow_time / total_span_time
        
        attributed_cost = weight * total_cost
        
        # Get unique services as contributors
        contributors = list(set(s.service for s in flow_span_list))
        
        # Calculate confidence
        confidences = [s.confidence for s in flow_span_list]
        confidence = aggregate_confidence(confidences)
        
        attribution = CostAttribution(
            tenant_id=tenant_id,
            flow_id=flow_id,
            time_window_start=time_window_start,
            time_window_end=time_window_end,
            estimated_cost=round(attributed_cost, 6),
            confidence=confidence,
            contributors=contributors[:10],
        )
        
        attributions.append(attribution)
    
    return attributions


async def save_attributions(
    session: AsyncSession,
    attributions: list[CostAttribution],
) -> None:
    """Persist cost attributions to database."""
    for attr in attributions:
        model = CostAttributionModel(
            tenant_id=attr.tenant_id,
            attribution_id=attr.attribution_id,
            flow_id=attr.flow_id,
            time_window_start=attr.time_window_start,
            time_window_end=attr.time_window_end,
            estimated_cost=attr.estimated_cost,
            confidence=attr.confidence,
            contributors=attr.contributors,
        )
        session.add(model)
    
    await session.flush()


# =============================================================================
# BUNDLE AGGREGATION
# =============================================================================

async def create_execution_bundle(
    session: AsyncSession,
    tenant_id: UUID,
    flow_id: UUID,
    time_window_start: datetime,
    time_window_end: datetime,
    environment: Environment = Environment.PRODUCTION,
) -> Optional[ExecutionPathBundle]:
    """
    Create an ExecutionPathBundle from spans and attributions.
    
    This is the core queryable entity.
    """
    # Get spans for this flow and window
    span_stmt = select(ExecutionSpanModel).where(
        ExecutionSpanModel.tenant_id == tenant_id,
        ExecutionSpanModel.flow_id == flow_id,
        ExecutionSpanModel.start_time >= time_window_start,
        ExecutionSpanModel.start_time < time_window_end,
    )
    span_result = await session.execute(span_stmt)
    spans = span_result.scalars().all()
    
    if not spans:
        return None
    
    # Calculate metrics
    total_requests = len(spans)
    error_count = sum(1 for s in spans if s.status.value == "error")
    error_rate = (error_count / total_requests * 100) if total_requests > 0 else 0
    
    # Calculate latencies
    durations = sorted([s.duration_ms for s in spans])
    p50_idx = int(len(durations) * 0.50)
    p95_idx = int(len(durations) * 0.95)
    p99_idx = int(len(durations) * 0.99)
    
    p50_latency = durations[p50_idx] if durations else 0
    p95_latency = durations[min(p95_idx, len(durations) - 1)] if durations else 0
    p99_latency = durations[min(p99_idx, len(durations) - 1)] if durations else 0
    
    # Get attributed cost
    cost_stmt = select(CostAttributionModel).where(
        CostAttributionModel.tenant_id == tenant_id,
        CostAttributionModel.flow_id == flow_id,
        CostAttributionModel.time_window_start == time_window_start,
    )
    cost_result = await session.execute(cost_stmt)
    attribution = cost_result.scalar_one_or_none()
    
    estimated_cost = attribution.estimated_cost if attribution else 0.0
    
    # Get contributors
    contributors = list(set(s.service for s in spans))[:5]
    
    # Calculate confidence
    confidences = [s.confidence for s in spans]
    confidence = aggregate_confidence(confidences)
    
    bundle = ExecutionPathBundle(
        tenant_id=tenant_id,
        environment=environment,
        flow_id=flow_id,
        time_window_start=time_window_start,
        time_window_end=time_window_end,
        total_requests=total_requests,
        error_count=error_count,
        error_rate=round(error_rate, 2),
        p50_latency_ms=round(p50_latency, 2),
        p95_latency_ms=round(p95_latency, 2),
        p99_latency_ms=round(p99_latency, 2),
        estimated_cost=estimated_cost,
        confidence=confidence,
        top_contributors=contributors,
    )
    
    return bundle


async def save_bundle(
    session: AsyncSession,
    bundle: ExecutionPathBundle,
) -> None:
    """Persist execution bundle to database."""
    model = ExecutionPathBundleModel(
        tenant_id=bundle.tenant_id,
        bundle_id=bundle.bundle_id,
        environment=bundle.environment,
        flow_id=bundle.flow_id,
        time_window_start=bundle.time_window_start,
        time_window_end=bundle.time_window_end,
        total_requests=bundle.total_requests,
        error_count=bundle.error_count,
        error_rate=bundle.error_rate,
        p50_latency_ms=bundle.p50_latency_ms,
        p95_latency_ms=bundle.p95_latency_ms,
        p99_latency_ms=bundle.p99_latency_ms,
        estimated_cost=bundle.estimated_cost,
        confidence=bundle.confidence,
        top_contributors=bundle.top_contributors,
    )
    session.add(model)
    await session.flush()
