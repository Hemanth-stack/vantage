"""
Tenant API Routes

Tenant management endpoints.
"""

from typing import Optional
from uuid import UUID
import hashlib
import secrets

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import Environment, CloudProvider
from app.models.database import Tenant
from app.infra.postgres import get_db

router = APIRouter(prefix="/tenants", tags=["tenants"])


# =============================================================================
# REQUEST/RESPONSE SCHEMAS
# =============================================================================

class TenantCreate(BaseModel):
    name: str
    slug: str
    environment: Environment = Environment.PRODUCTION
    region: str = "us-east-1"
    cloud_provider: CloudProvider = CloudProvider.AWS


class TenantResponse(BaseModel):
    id: UUID
    name: str
    slug: str
    environment: Environment
    region: str
    cloud_provider: CloudProvider
    is_active: bool
    
    class Config:
        from_attributes = True


class TenantWithApiKey(TenantResponse):
    api_key: str  # Only returned on creation


# =============================================================================
# ENDPOINTS
# =============================================================================

@router.post("", response_model=TenantWithApiKey, status_code=status.HTTP_201_CREATED)
async def create_tenant(
    data: TenantCreate,
    db: AsyncSession = Depends(get_db),
):
    """Create a new tenant with API key."""
    # Check slug uniqueness
    stmt = select(Tenant).where(Tenant.slug == data.slug)
    result = await db.execute(stmt)
    existing = result.scalar_one_or_none()
    
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Tenant with slug '{data.slug}' already exists",
        )
    
    # Generate API key
    api_key = f"vnt_{secrets.token_urlsafe(32)}"
    api_key_hash = hashlib.sha256(api_key.encode()).hexdigest()
    
    tenant = Tenant(
        name=data.name,
        slug=data.slug,
        environment=data.environment,
        region=data.region,
        cloud_provider=data.cloud_provider,
        api_key_hash=api_key_hash,
    )
    
    db.add(tenant)
    await db.flush()
    
    return TenantWithApiKey(
        id=tenant.id,
        name=tenant.name,
        slug=tenant.slug,
        environment=tenant.environment,
        region=tenant.region,
        cloud_provider=tenant.cloud_provider,
        is_active=tenant.is_active,
        api_key=api_key,
    )


@router.get("", response_model=list[TenantResponse])
async def list_tenants(
    db: AsyncSession = Depends(get_db),
):
    """List all tenants."""
    stmt = select(Tenant).order_by(Tenant.created_at.desc())
    result = await db.execute(stmt)
    tenants = result.scalars().all()
    
    return tenants


@router.get("/{tenant_id}", response_model=TenantResponse)
async def get_tenant(
    tenant_id: UUID,
    db: AsyncSession = Depends(get_db),
):
    """Get a tenant by ID."""
    stmt = select(Tenant).where(Tenant.id == tenant_id)
    result = await db.execute(stmt)
    tenant = result.scalar_one_or_none()
    
    if not tenant:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tenant not found",
        )
    
    return tenant


@router.delete("/{tenant_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_tenant(
    tenant_id: UUID,
    db: AsyncSession = Depends(get_db),
):
    """Delete a tenant (soft delete - sets inactive)."""
    stmt = select(Tenant).where(Tenant.id == tenant_id)
    result = await db.execute(stmt)
    tenant = result.scalar_one_or_none()
    
    if not tenant:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tenant not found",
        )
    
    tenant.is_active = False
    await db.flush()
