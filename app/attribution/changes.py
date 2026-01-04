"""
Change Correlation Engine (Blame Engine)

Correlates incidents to changes.
Outputs SUSPECTS, not VERDICTS.
"""

from datetime import datetime, timedelta
from typing import Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.schemas import IncidentWindow, ChangeEvent, ChangeSuspect
from app.core.constants import ChangeCorrelationWindow
from app.models.database import ChangeEventModel, ChangeSuspectModel


# =============================================================================
# CHANGE CORRELATION
# =============================================================================

async def correlate_changes(
    session: AsyncSession,
    incident: IncidentWindow,
) -> list[ChangeSuspect]:
    """
    Find change events that may have caused an incident.
    
    Heuristic, not magic:
    - Look for changes within time window
    - Rank by service overlap, time proximity, deploy type
    - Return top 3 suspects
    
    We output SUSPECTS, not VERDICTS.
    This avoids legal + trust issues.
    """
    # Define search window
    window_start = incident.start_time - timedelta(
        minutes=ChangeCorrelationWindow.MINUTES_BEFORE
    )
    window_end = incident.start_time + timedelta(
        minutes=ChangeCorrelationWindow.MINUTES_AFTER
    )
    
    # Get candidate changes
    stmt = select(ChangeEventModel).where(
        ChangeEventModel.tenant_id == incident.tenant_id,
        ChangeEventModel.timestamp >= window_start,
        ChangeEventModel.timestamp <= window_end,
    )
    result = await session.execute(stmt)
    candidates = result.scalars().all()
    
    if not candidates:
        return []
    
    # Score each candidate
    scored = []
    for change in candidates:
        score, reasons = _score_change(change, incident)
        scored.append((change, score, reasons))
    
    # Sort by score descending
    scored.sort(key=lambda x: x[1], reverse=True)
    
    # Take top N
    top_candidates = scored[:ChangeCorrelationWindow.MAX_SUSPECTS]
    
    # Create suspects
    suspects = []
    for rank, (change, score, reasons) in enumerate(top_candidates, start=1):
        suspect = ChangeSuspect(
            tenant_id=incident.tenant_id,
            incident_id=incident.incident_id,
            change_event_id=change.event_id,
            rank=rank,
            score=score,
            reasons=reasons,
        )
        suspects.append(suspect)
    
    return suspects


def _score_change(
    change: ChangeEventModel,
    incident: IncidentWindow,
) -> tuple[float, list[str]]:
    """
    Score a change for correlation to incident.
    
    Returns (score, list of reasons).
    """
    score = 0.0
    reasons = []
    
    # Time proximity (closer = higher score)
    time_diff = abs((change.timestamp - incident.start_time).total_seconds())
    if time_diff < 60:  # Within 1 minute
        score += 0.4
        reasons.append("time_proximity:very_close")
    elif time_diff < 300:  # Within 5 minutes
        score += 0.3
        reasons.append("time_proximity:close")
    elif time_diff < 900:  # Within 15 minutes
        score += 0.1
        reasons.append("time_proximity:moderate")
    
    # Service overlap
    if change.affected_services and incident.affected_services:
        overlap = set(change.affected_services) & set(incident.affected_services)
        if overlap:
            score += 0.3
            reasons.append(f"service_overlap:{','.join(overlap)}")
    
    # Deploy type
    if change.deploy_type:
        if change.deploy_type == "deploy":
            score += 0.1
            reasons.append("deploy_type:deploy")
        elif change.deploy_type == "hotfix":
            score += 0.2
            reasons.append("deploy_type:hotfix")
        elif change.deploy_type == "rollback":
            score += 0.05  # Rollbacks usually fix things
            reasons.append("deploy_type:rollback")
    
    # File path hints
    if change.files_changed:
        sensitive_patterns = [
            "config",
            "database",
            "migration",
            "deploy",
            "infra",
            "env",
        ]
        for pattern in sensitive_patterns:
            if any(pattern in f.lower() for f in change.files_changed):
                score += 0.1
                reasons.append(f"file_path_match:{pattern}")
                break
    
    return min(score, 1.0), reasons


async def save_suspects(
    session: AsyncSession,
    suspects: list[ChangeSuspect],
) -> None:
    """Persist suspects to database."""
    for suspect in suspects:
        model = ChangeSuspectModel(
            tenant_id=suspect.tenant_id,
            suspect_id=suspect.suspect_id,
            incident_id=suspect.incident_id,
            change_event_id=suspect.change_event_id,
            rank=suspect.rank,
            score=suspect.score,
            reasons=suspect.reasons,
        )
        session.add(model)
    
    await session.flush()


# =============================================================================
# HELPER FUNCTIONS
# =============================================================================

async def get_recent_changes(
    session: AsyncSession,
    tenant_id: UUID,
    lookback_hours: int = 24,
) -> list[ChangeEvent]:
    """Get recent change events for a tenant."""
    since = datetime.utcnow() - timedelta(hours=lookback_hours)
    
    stmt = select(ChangeEventModel).where(
        ChangeEventModel.tenant_id == tenant_id,
        ChangeEventModel.timestamp >= since,
    ).order_by(ChangeEventModel.timestamp.desc())
    
    result = await session.execute(stmt)
    models = result.scalars().all()
    
    return [_model_to_schema(m) for m in models]


def _model_to_schema(model: ChangeEventModel) -> ChangeEvent:
    """Convert database model to schema."""
    return ChangeEvent(
        event_id=model.event_id,
        tenant_id=model.tenant_id,
        source=model.source,
        vendor_event_id=model.vendor_event_id,
        repository=model.repository,
        branch=model.branch,
        commit_sha=model.commit_sha,
        commit_message=model.commit_message,
        author=model.author,
        timestamp=model.timestamp,
        affected_services=model.affected_services or [],
        files_changed=model.files_changed or [],
        deploy_type=model.deploy_type,
        created_at=model.created_at,
    )
