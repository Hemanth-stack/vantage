"""
Webhooks API Routes

GitHub webhook receiver and data freshness endpoints.
"""

from datetime import datetime
from typing import Optional
from uuid import UUID
import hashlib
import hmac

from fastapi import APIRouter, Depends, HTTPException, Header, Request, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.constants import VendorSource, FreshnessStatus
from app.models.database import Tenant, ChangeEventModel
from app.ingest.github import process_github_webhook
from app.infra.postgres import get_db
from app.infra.redis import FreshnessTracker

settings = get_settings()
router = APIRouter(tags=["webhooks"])


# =============================================================================
# RESPONSE SCHEMAS
# =============================================================================

class WebhookResponse(BaseModel):
    status: str
    message: str
    event_id: Optional[UUID] = None


class FreshnessResponse(BaseModel):
    source: VendorSource
    status: FreshnessStatus
    last_sync: Optional[datetime]
    reason: Optional[str]


# =============================================================================
# GITHUB WEBHOOK
# =============================================================================

@router.post("/webhooks/github/{tenant_id}", response_model=WebhookResponse)
async def github_webhook(
    tenant_id: UUID,
    request: Request,
    x_github_event: str = Header(..., alias="X-GitHub-Event"),
    x_hub_signature_256: Optional[str] = Header(None, alias="X-Hub-Signature-256"),
    db: AsyncSession = Depends(get_db),
):
    """
    Receive GitHub webhook events.
    
    Processes push and deployment events for change tracking.
    """
    # Verify tenant exists
    tenant_stmt = select(Tenant).where(Tenant.id == tenant_id)
    tenant_result = await db.execute(tenant_stmt)
    tenant = tenant_result.scalar_one_or_none()
    
    if not tenant:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tenant not found",
        )
    
    # Get raw body
    body = await request.body()
    
    # Verify signature if secret is configured
    if settings.github_webhook_secret:
        if not x_hub_signature_256:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Missing signature",
            )
        
        expected = hmac.new(
            settings.github_webhook_secret.encode(),
            body,
            hashlib.sha256,
        ).hexdigest()
        
        signature = x_hub_signature_256.replace("sha256=", "")
        
        if not hmac.compare_digest(signature, expected):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid signature",
            )
    
    # Parse payload
    try:
        payload = await request.json()
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid JSON payload",
        )
    
    # Process event
    change_event = process_github_webhook(tenant_id, x_github_event, payload)
    
    if not change_event:
        return WebhookResponse(
            status="ignored",
            message=f"Event type '{x_github_event}' not processed",
        )
    
    # Persist change event
    model = ChangeEventModel(
        tenant_id=change_event.tenant_id,
        event_id=change_event.event_id,
        source=change_event.source,
        vendor_event_id=change_event.vendor_event_id,
        repository=change_event.repository,
        branch=change_event.branch,
        commit_sha=change_event.commit_sha,
        commit_message=change_event.commit_message,
        author=change_event.author,
        timestamp=change_event.timestamp,
        affected_services=change_event.affected_services,
        files_changed=change_event.files_changed,
        deploy_type=change_event.deploy_type,
    )
    db.add(model)
    await db.flush()
    
    # Update freshness
    await FreshnessTracker.mark_success(tenant_id, VendorSource.GITHUB)
    
    return WebhookResponse(
        status="processed",
        message=f"Processed {x_github_event} event",
        event_id=change_event.event_id,
    )


# =============================================================================
# DATA FRESHNESS
# =============================================================================

@router.get("/freshness/{tenant_id}", response_model=list[FreshnessResponse])
async def get_data_freshness(
    tenant_id: UUID,
):
    """
    Get data freshness status for all sources.
    
    This shows the health of each integration.
    We never say "broken". We say "stale with context."
    """
    sources = [
        VendorSource.DATADOG,
        VendorSource.AWS_CLOUDWATCH,
        VendorSource.AWS_COST_EXPLORER,
        VendorSource.GITHUB,
    ]
    
    freshness_list = []
    
    for source in sources:
        data = await FreshnessTracker.get(tenant_id, source)
        
        freshness_list.append(FreshnessResponse(
            source=source,
            status=FreshnessStatus(data["status"]),
            last_sync=datetime.fromisoformat(data["last_sync"]) if data.get("last_sync") else None,
            reason=data.get("reason"),
        ))
    
    return freshness_list
