"""
Flows API Routes

Execution flow query endpoints.
"""

from datetime import datetime, timedelta
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import Environment
from app.models.database import ExecutionFlowModel, ExecutionPathBundleModel
from app.infra.postgres import get_db
from app.normalize.confidence import confidence_label

router = APIRouter(prefix="/flows", tags=["flows"])


# =============================================================================
# RESPONSE SCHEMAS
# =============================================================================

class FlowResponse(BaseModel):
    flow_id: UUID
    tenant_id: UUID
    canonical_name: str
    normalized_path: str
    aliases: list[str]
    confidence: float
    confidence_label: str
    total_requests: int
    first_seen: datetime
    last_seen: datetime
    
    class Config:
        from_attributes = True


class FlowSummary(BaseModel):
    flow_id: UUID
    canonical_name: str
    normalized_path: str
    total_requests: int
    error_rate: float
    p95_latency_ms: float
    estimated_cost: float
    confidence: float
    confidence_label: str


class FlowDetail(FlowResponse):
    recent_bundles: list["BundleResponse"]


class BundleResponse(BaseModel):
    bundle_id: UUID
    time_window_start: datetime
    time_window_end: datetime
    total_requests: int
    error_count: int
    error_rate: float
    p50_latency_ms: float
    p95_latency_ms: float
    p99_latency_ms: float
    estimated_cost: float
    confidence: float
    top_contributors: list[str]
    
    class Config:
        from_attributes = True


# =============================================================================
# ENDPOINTS
# =============================================================================

@router.get("", response_model=list[FlowSummary])
async def list_flows(
    tenant_id: UUID,
    hours: int = Query(default=24, ge=1, le=168),
    db: AsyncSession = Depends(get_db),
):
    """
    List all flows for a tenant with aggregated metrics.
    
    Returns summary of each flow including cost and performance.
    """
    since = datetime.utcnow() - timedelta(hours=hours)
    
    # Get flows with aggregated bundle metrics
    stmt = select(
        ExecutionFlowModel.flow_id,
        ExecutionFlowModel.canonical_name,
        ExecutionFlowModel.normalized_path,
        ExecutionFlowModel.confidence,
        func.sum(ExecutionPathBundleModel.total_requests).label("total_requests"),
        func.avg(ExecutionPathBundleModel.error_rate).label("error_rate"),
        func.avg(ExecutionPathBundleModel.p95_latency_ms).label("p95_latency_ms"),
        func.sum(ExecutionPathBundleModel.estimated_cost).label("estimated_cost"),
    ).join(
        ExecutionPathBundleModel,
        (ExecutionFlowModel.tenant_id == ExecutionPathBundleModel.tenant_id) &
        (ExecutionFlowModel.flow_id == ExecutionPathBundleModel.flow_id),
        isouter=True,
    ).where(
        ExecutionFlowModel.tenant_id == tenant_id,
        ExecutionPathBundleModel.time_window_start >= since,
    ).group_by(
        ExecutionFlowModel.flow_id,
        ExecutionFlowModel.canonical_name,
        ExecutionFlowModel.normalized_path,
        ExecutionFlowModel.confidence,
    ).order_by(
        func.sum(ExecutionPathBundleModel.estimated_cost).desc().nullslast(),
    )
    
    result = await db.execute(stmt)
    rows = result.all()
    
    summaries = []
    for row in rows:
        summaries.append(FlowSummary(
            flow_id=row.flow_id,
            canonical_name=row.canonical_name,
            normalized_path=row.normalized_path,
            total_requests=row.total_requests or 0,
            error_rate=round(row.error_rate or 0, 2),
            p95_latency_ms=round(row.p95_latency_ms or 0, 2),
            estimated_cost=round(row.estimated_cost or 0, 4),
            confidence=row.confidence,
            confidence_label=confidence_label(row.confidence),
        ))
    
    return summaries


@router.get("/{flow_id}", response_model=FlowDetail)
async def get_flow(
    tenant_id: UUID,
    flow_id: UUID,
    hours: int = Query(default=24, ge=1, le=168),
    db: AsyncSession = Depends(get_db),
):
    """Get detailed flow information with recent bundles."""
    # Get flow
    flow_stmt = select(ExecutionFlowModel).where(
        ExecutionFlowModel.tenant_id == tenant_id,
        ExecutionFlowModel.flow_id == flow_id,
    )
    flow_result = await db.execute(flow_stmt)
    flow = flow_result.scalar_one_or_none()
    
    if not flow:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Flow not found",
        )
    
    # Get recent bundles
    since = datetime.utcnow() - timedelta(hours=hours)
    
    bundle_stmt = select(ExecutionPathBundleModel).where(
        ExecutionPathBundleModel.tenant_id == tenant_id,
        ExecutionPathBundleModel.flow_id == flow_id,
        ExecutionPathBundleModel.time_window_start >= since,
    ).order_by(
        ExecutionPathBundleModel.time_window_start.desc(),
    ).limit(100)
    
    bundle_result = await db.execute(bundle_stmt)
    bundles = bundle_result.scalars().all()
    
    return FlowDetail(
        flow_id=flow.flow_id,
        tenant_id=flow.tenant_id,
        canonical_name=flow.canonical_name,
        normalized_path=flow.normalized_path,
        aliases=flow.aliases or [],
        confidence=flow.confidence,
        confidence_label=confidence_label(flow.confidence),
        total_requests=flow.total_requests,
        first_seen=flow.first_seen,
        last_seen=flow.last_seen,
        recent_bundles=[
            BundleResponse(
                bundle_id=b.bundle_id,
                time_window_start=b.time_window_start,
                time_window_end=b.time_window_end,
                total_requests=b.total_requests,
                error_count=b.error_count,
                error_rate=b.error_rate,
                p50_latency_ms=b.p50_latency_ms,
                p95_latency_ms=b.p95_latency_ms,
                p99_latency_ms=b.p99_latency_ms,
                estimated_cost=b.estimated_cost,
                confidence=b.confidence,
                top_contributors=b.top_contributors or [],
            )
            for b in bundles
        ],
    )


@router.get("/top-cost", response_model=list[FlowSummary])
async def get_top_cost_flows(
    tenant_id: UUID,
    hours: int = Query(default=24, ge=1, le=168),
    limit: int = Query(default=10, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
):
    """Get flows sorted by cost (highest first)."""
    since = datetime.utcnow() - timedelta(hours=hours)
    
    stmt = select(
        ExecutionFlowModel.flow_id,
        ExecutionFlowModel.canonical_name,
        ExecutionFlowModel.normalized_path,
        ExecutionFlowModel.confidence,
        func.sum(ExecutionPathBundleModel.total_requests).label("total_requests"),
        func.avg(ExecutionPathBundleModel.error_rate).label("error_rate"),
        func.avg(ExecutionPathBundleModel.p95_latency_ms).label("p95_latency_ms"),
        func.sum(ExecutionPathBundleModel.estimated_cost).label("estimated_cost"),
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
    ).limit(limit)
    
    result = await db.execute(stmt)
    rows = result.all()
    
    return [
        FlowSummary(
            flow_id=row.flow_id,
            canonical_name=row.canonical_name,
            normalized_path=row.normalized_path,
            total_requests=row.total_requests or 0,
            error_rate=round(row.error_rate or 0, 2),
            p95_latency_ms=round(row.p95_latency_ms or 0, 2),
            estimated_cost=round(row.estimated_cost or 0, 4),
            confidence=row.confidence,
            confidence_label=confidence_label(row.confidence),
        )
        for row in rows
    ]
