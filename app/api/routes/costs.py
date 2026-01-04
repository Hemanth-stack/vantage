"""
Costs API Routes

Cost breakdown and analysis endpoints.
"""

from datetime import datetime, timedelta
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.database import (
    CostAttributionModel,
    ExecutionPathBundleModel,
    ExecutionFlowModel,
)
from app.infra.postgres import get_db
from app.normalize.confidence import confidence_label

router = APIRouter(prefix="/costs", tags=["costs"])


# =============================================================================
# RESPONSE SCHEMAS
# =============================================================================

class CostSummary(BaseModel):
    tenant_id: UUID
    time_window_start: datetime
    time_window_end: datetime
    total_cost: float
    total_requests: int
    cost_per_request: float
    top_flows: list["FlowCostBreakdown"]


class FlowCostBreakdown(BaseModel):
    flow_id: UUID
    canonical_name: str
    normalized_path: str
    estimated_cost: float
    percentage: float
    total_requests: int
    cost_per_request: float
    confidence: float
    confidence_label: str


class CostTrend(BaseModel):
    timestamp: datetime
    estimated_cost: float
    total_requests: int


class ServiceCostBreakdown(BaseModel):
    service: str
    estimated_cost: float
    percentage: float


# =============================================================================
# ENDPOINTS
# =============================================================================

@router.get("/summary", response_model=CostSummary)
async def get_cost_summary(
    tenant_id: UUID,
    hours: int = Query(default=24, ge=1, le=168),
    db: AsyncSession = Depends(get_db),
):
    """Get cost summary for a tenant."""
    since = datetime.utcnow() - timedelta(hours=hours)
    now = datetime.utcnow()
    
    # Get totals
    total_stmt = select(
        func.sum(ExecutionPathBundleModel.estimated_cost).label("total_cost"),
        func.sum(ExecutionPathBundleModel.total_requests).label("total_requests"),
    ).where(
        ExecutionPathBundleModel.tenant_id == tenant_id,
        ExecutionPathBundleModel.time_window_start >= since,
    )
    
    total_result = await db.execute(total_stmt)
    total_row = total_result.one()
    
    total_cost = total_row.total_cost or 0
    total_requests = total_row.total_requests or 0
    cost_per_request = (total_cost / total_requests) if total_requests > 0 else 0
    
    # Get top flows by cost
    flow_stmt = select(
        ExecutionFlowModel.flow_id,
        ExecutionFlowModel.canonical_name,
        ExecutionFlowModel.normalized_path,
        ExecutionFlowModel.confidence,
        func.sum(ExecutionPathBundleModel.estimated_cost).label("estimated_cost"),
        func.sum(ExecutionPathBundleModel.total_requests).label("total_requests"),
    ).join(
        ExecutionPathBundleModel,
        (ExecutionFlowModel.tenant_id == ExecutionPathBundleModel.tenant_id) &
        (ExecutionFlowModel.flow_id == ExecutionPathBundleModel.flow_id),
    ).where(
        ExecutionFlowModel.tenant_id == tenant_id,
        ExecutionPathBundleModel.time_window_start >= since,
    ).group_by(
        ExecutionFlowModel.flow_id,
        ExecutionFlowModel.canonical_name,
        ExecutionFlowModel.normalized_path,
        ExecutionFlowModel.confidence,
    ).order_by(
        func.sum(ExecutionPathBundleModel.estimated_cost).desc(),
    ).limit(10)
    
    flow_result = await db.execute(flow_stmt)
    flow_rows = flow_result.all()
    
    top_flows = []
    for row in flow_rows:
        flow_cost = row.estimated_cost or 0
        flow_requests = row.total_requests or 0
        
        top_flows.append(FlowCostBreakdown(
            flow_id=row.flow_id,
            canonical_name=row.canonical_name,
            normalized_path=row.normalized_path,
            estimated_cost=round(flow_cost, 4),
            percentage=round((flow_cost / total_cost * 100) if total_cost > 0 else 0, 2),
            total_requests=flow_requests,
            cost_per_request=round((flow_cost / flow_requests) if flow_requests > 0 else 0, 6),
            confidence=row.confidence,
            confidence_label=confidence_label(row.confidence),
        ))
    
    return CostSummary(
        tenant_id=tenant_id,
        time_window_start=since,
        time_window_end=now,
        total_cost=round(total_cost, 4),
        total_requests=total_requests,
        cost_per_request=round(cost_per_request, 6),
        top_flows=top_flows,
    )


@router.get("/trends", response_model=list[CostTrend])
async def get_cost_trends(
    tenant_id: UUID,
    hours: int = Query(default=24, ge=1, le=168),
    db: AsyncSession = Depends(get_db),
):
    """Get cost trends over time (hourly buckets)."""
    since = datetime.utcnow() - timedelta(hours=hours)
    
    # Group by hour
    stmt = select(
        func.date_trunc("hour", ExecutionPathBundleModel.time_window_start).label("hour"),
        func.sum(ExecutionPathBundleModel.estimated_cost).label("estimated_cost"),
        func.sum(ExecutionPathBundleModel.total_requests).label("total_requests"),
    ).where(
        ExecutionPathBundleModel.tenant_id == tenant_id,
        ExecutionPathBundleModel.time_window_start >= since,
    ).group_by(
        func.date_trunc("hour", ExecutionPathBundleModel.time_window_start),
    ).order_by(
        func.date_trunc("hour", ExecutionPathBundleModel.time_window_start),
    )
    
    result = await db.execute(stmt)
    rows = result.all()
    
    return [
        CostTrend(
            timestamp=row.hour,
            estimated_cost=round(row.estimated_cost or 0, 4),
            total_requests=row.total_requests or 0,
        )
        for row in rows
    ]


@router.get("/by-service", response_model=list[ServiceCostBreakdown])
async def get_costs_by_service(
    tenant_id: UUID,
    hours: int = Query(default=24, ge=1, le=168),
    db: AsyncSession = Depends(get_db),
):
    """Get cost breakdown by service."""
    since = datetime.utcnow() - timedelta(hours=hours)
    
    # Get attributions with contributors
    stmt = select(CostAttributionModel).where(
        CostAttributionModel.tenant_id == tenant_id,
        CostAttributionModel.time_window_start >= since,
    )
    
    result = await db.execute(stmt)
    attributions = result.scalars().all()
    
    # Aggregate by service
    service_costs: dict[str, float] = {}
    total_cost = 0.0
    
    for attr in attributions:
        if not attr.contributors:
            continue
        
        # Split cost equally among contributors
        cost_per_service = attr.estimated_cost / len(attr.contributors)
        
        for service in attr.contributors:
            service_costs[service] = service_costs.get(service, 0) + cost_per_service
            total_cost += cost_per_service
    
    # Sort by cost
    sorted_services = sorted(
        service_costs.items(),
        key=lambda x: x[1],
        reverse=True,
    )
    
    return [
        ServiceCostBreakdown(
            service=service,
            estimated_cost=round(cost, 4),
            percentage=round((cost / total_cost * 100) if total_cost > 0 else 0, 2),
        )
        for service, cost in sorted_services
    ]
