"""
Incidents API Routes

Incident detection and correlation endpoints.
"""

from datetime import datetime, timedelta
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.database import IncidentWindowModel, ChangeSuspectModel, ChangeEventModel
from app.infra.postgres import get_db

router = APIRouter(prefix="/incidents", tags=["incidents"])


# =============================================================================
# RESPONSE SCHEMAS
# =============================================================================

class IncidentResponse(BaseModel):
    incident_id: UUID
    tenant_id: UUID
    start_time: datetime
    end_time: Optional[datetime]
    duration_minutes: Optional[float]
    affected_services: list[str]
    affected_flows: list[UUID]
    error_rate_spike: Optional[float]
    latency_spike_ms: Optional[float]
    baseline_error_rate: Optional[float]
    baseline_latency_ms: Optional[float]
    estimated_cost_impact: Optional[float]
    is_resolved: bool
    created_at: datetime
    
    class Config:
        from_attributes = True


class SuspectResponse(BaseModel):
    suspect_id: UUID
    change_event_id: UUID
    rank: int
    score: float
    reasons: list[str]
    # Change details
    repository: Optional[str]
    commit_sha: Optional[str]
    commit_message: Optional[str]
    author: Optional[str]
    timestamp: Optional[datetime]


class IncidentDetailResponse(IncidentResponse):
    suspects: list[SuspectResponse]


# =============================================================================
# ENDPOINTS
# =============================================================================

@router.get("", response_model=list[IncidentResponse])
async def list_incidents(
    tenant_id: UUID,
    hours: int = Query(default=24, ge=1, le=168),
    resolved: Optional[bool] = None,
    db: AsyncSession = Depends(get_db),
):
    """List incidents for a tenant."""
    since = datetime.utcnow() - timedelta(hours=hours)
    
    stmt = select(IncidentWindowModel).where(
        IncidentWindowModel.tenant_id == tenant_id,
        IncidentWindowModel.start_time >= since,
    )
    
    if resolved is not None:
        stmt = stmt.where(IncidentWindowModel.is_resolved == resolved)
    
    stmt = stmt.order_by(IncidentWindowModel.start_time.desc())
    
    result = await db.execute(stmt)
    incidents = result.scalars().all()
    
    return incidents


@router.get("/{incident_id}", response_model=IncidentDetailResponse)
async def get_incident(
    tenant_id: UUID,
    incident_id: UUID,
    db: AsyncSession = Depends(get_db),
):
    """Get incident details with suspects."""
    # Get incident
    incident_stmt = select(IncidentWindowModel).where(
        IncidentWindowModel.tenant_id == tenant_id,
        IncidentWindowModel.incident_id == incident_id,
    )
    incident_result = await db.execute(incident_stmt)
    incident = incident_result.scalar_one_or_none()
    
    if not incident:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Incident not found",
        )
    
    # Get suspects with change details
    suspect_stmt = select(
        ChangeSuspectModel,
        ChangeEventModel,
    ).join(
        ChangeEventModel,
        (ChangeSuspectModel.tenant_id == ChangeEventModel.tenant_id) &
        (ChangeSuspectModel.change_event_id == ChangeEventModel.event_id),
    ).where(
        ChangeSuspectModel.tenant_id == tenant_id,
        ChangeSuspectModel.incident_id == incident_id,
    ).order_by(ChangeSuspectModel.rank)
    
    suspect_result = await db.execute(suspect_stmt)
    suspect_rows = suspect_result.all()
    
    suspects = [
        SuspectResponse(
            suspect_id=suspect.suspect_id,
            change_event_id=suspect.change_event_id,
            rank=suspect.rank,
            score=suspect.score,
            reasons=suspect.reasons or [],
            repository=change.repository,
            commit_sha=change.commit_sha,
            commit_message=change.commit_message,
            author=change.author,
            timestamp=change.timestamp,
        )
        for suspect, change in suspect_rows
    ]
    
    return IncidentDetailResponse(
        incident_id=incident.incident_id,
        tenant_id=incident.tenant_id,
        start_time=incident.start_time,
        end_time=incident.end_time,
        duration_minutes=incident.duration_minutes,
        affected_services=incident.affected_services or [],
        affected_flows=incident.affected_flows or [],
        error_rate_spike=incident.error_rate_spike,
        latency_spike_ms=incident.latency_spike_ms,
        baseline_error_rate=incident.baseline_error_rate,
        baseline_latency_ms=incident.baseline_latency_ms,
        estimated_cost_impact=incident.estimated_cost_impact,
        is_resolved=incident.is_resolved,
        created_at=incident.created_at,
        suspects=suspects,
    )


@router.post("/{incident_id}/resolve", response_model=IncidentResponse)
async def resolve_incident(
    tenant_id: UUID,
    incident_id: UUID,
    db: AsyncSession = Depends(get_db),
):
    """Mark an incident as resolved."""
    stmt = select(IncidentWindowModel).where(
        IncidentWindowModel.tenant_id == tenant_id,
        IncidentWindowModel.incident_id == incident_id,
    )
    result = await db.execute(stmt)
    incident = result.scalar_one_or_none()
    
    if not incident:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Incident not found",
        )
    
    incident.is_resolved = True
    incident.end_time = datetime.utcnow()
    
    if incident.start_time:
        duration = (incident.end_time - incident.start_time).total_seconds() / 60
        incident.duration_minutes = duration
    
    await db.flush()
    
    return incident
