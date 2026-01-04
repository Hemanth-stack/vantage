"""
Core Entity Schemas

These are the normalized entities that power the entire platform.
Vendor data is input. These entities are output.
"""

from datetime import datetime
from typing import Optional
from uuid import UUID, uuid4
from pydantic import BaseModel, Field

from app.core.constants import (
    Environment,
    CloudProvider,
    ExecutionStatus,
    ResourceType,
    VendorSource,
    FreshnessStatus,
)


# =============================================================================
# TENANT CONTEXT (Mandatory on every entity)
# =============================================================================

class TenantContext(BaseModel):
    """
    Every entity is born with tenant_id and never exists without it.
    There is NO such thing as a global span, path, or cost.
    """
    tenant_id: UUID
    environment: Environment = Environment.PRODUCTION
    region: str = "us-east-1"
    cloud_provider: CloudProvider = CloudProvider.AWS


# =============================================================================
# EXECUTION SPAN (Raw, short-lived)
# =============================================================================

class ExecutionSpan(BaseModel):
    """
    Normalized span from any observability vendor.
    
    Retention: 24-48 hours only.
    Gets compacted into ExecutionPathBundle.
    """
    id: UUID = Field(default_factory=uuid4)
    tenant_id: UUID
    
    # Correlation
    request_path_id: Optional[UUID] = None
    flow_id: Optional[UUID] = None
    trace_id: Optional[str] = None
    parent_span_id: Optional[str] = None
    
    # Identity
    vendor: VendorSource
    vendor_span_id: str
    service: str
    operation: str
    
    # Timing
    start_time: datetime
    duration_ms: float
    
    # Outcome
    status: ExecutionStatus = ExecutionStatus.OK
    error_message: Optional[str] = None
    
    # Confidence
    confidence: float = 0.95
    
    # Metadata
    created_at: datetime = Field(default_factory=datetime.utcnow)


# =============================================================================
# EXECUTION FLOW (Core business entity)
# =============================================================================

class ExecutionFlow(BaseModel):
    """
    A stable business entity representing a normalized request path.
    
    Replaces raw URLs with canonical names.
    Stores aliases for self-healing normalization.
    """
    flow_id: UUID = Field(default_factory=uuid4)
    tenant_id: UUID
    
    # Identity
    canonical_name: str  # e.g., "Checkout", "OrderCreation"
    normalized_path: str  # e.g., "POST:/orders/{id}"
    
    # Aliases (for collision resolution)
    aliases: list[str] = Field(default_factory=list)
    # e.g., ["POST:/checkout", "POST:/v1/purchase_orders/{uuid}"]
    
    # Confidence
    confidence: float = 0.92
    
    # Stats
    first_seen: datetime = Field(default_factory=datetime.utcnow)
    last_seen: datetime = Field(default_factory=datetime.utcnow)
    total_requests: int = 0
    
    # Metadata
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


# =============================================================================
# EXECUTION PATH BUNDLE (The real core entity)
# =============================================================================

class ExecutionPathBundle(BaseModel):
    """
    Aggregated execution data over a time window.
    
    This is:
    - queryable
    - cacheable
    - billable
    - explainable to execs
    
    Everything else feeds THIS.
    """
    bundle_id: UUID = Field(default_factory=uuid4)
    tenant_id: UUID
    environment: Environment
    
    # Identity
    flow_id: UUID
    
    # Time window (5-minute buckets)
    time_window_start: datetime
    time_window_end: datetime
    
    # Metrics
    total_requests: int
    error_count: int
    error_rate: float  # percentage
    
    # Latency (milliseconds)
    p50_latency_ms: float
    p95_latency_ms: float
    p99_latency_ms: float
    
    # Cost
    estimated_cost: float  # in USD
    
    # Confidence
    confidence: float
    
    # Attribution
    top_contributors: list[str] = Field(default_factory=list)
    # e.g., ["orders-service", "payments-db"]
    
    # Metadata
    created_at: datetime = Field(default_factory=datetime.utcnow)


# =============================================================================
# RESOURCE COST SAMPLE
# =============================================================================

class ResourceCostSample(BaseModel):
    """
    Raw cost metrics from cloud provider.
    
    Used for cost attribution, not billing.
    We match RELATIVE DELTAS, not exact AWS billing.
    """
    sample_id: UUID = Field(default_factory=uuid4)
    tenant_id: UUID
    
    # Identity
    resource_type: ResourceType
    resource_id: str  # e.g., "i-1234567890abcdef0"
    service: Optional[str] = None  # linked service name
    
    # Timing
    timestamp: datetime
    
    # Metrics
    cpu_ms: float = 0.0
    memory_mb_ms: float = 0.0
    network_bytes: float = 0.0
    
    # Cost
    estimated_cost: float = 0.0  # in USD
    
    # Metadata
    created_at: datetime = Field(default_factory=datetime.utcnow)


# =============================================================================
# COST ATTRIBUTION
# =============================================================================

class CostAttribution(BaseModel):
    """
    Attributed cost to a specific execution flow.
    
    This is where infra → behavior.
    """
    attribution_id: UUID = Field(default_factory=uuid4)
    tenant_id: UUID
    
    # Target
    flow_id: UUID
    request_path_id: Optional[UUID] = None
    
    # Time window
    time_window_start: datetime
    time_window_end: datetime
    
    # Cost
    estimated_cost: float  # in USD
    
    # Confidence
    confidence: float
    
    # Contributors (services that drove cost)
    contributors: list[str] = Field(default_factory=list)
    
    # Metadata
    created_at: datetime = Field(default_factory=datetime.utcnow)


# =============================================================================
# INCIDENT WINDOW
# =============================================================================

class IncidentWindow(BaseModel):
    """
    Detected anomaly/incident time window.
    
    Simple, deterministic detection first.
    No ML. No seasonality. Just truth.
    """
    incident_id: UUID = Field(default_factory=uuid4)
    tenant_id: UUID
    
    # Timing
    start_time: datetime
    end_time: Optional[datetime] = None
    duration_minutes: Optional[float] = None
    
    # Scope
    affected_services: list[str] = Field(default_factory=list)
    affected_flows: list[UUID] = Field(default_factory=list)
    
    # Metrics
    error_rate_spike: Optional[float] = None
    latency_spike_ms: Optional[float] = None
    baseline_error_rate: Optional[float] = None
    baseline_latency_ms: Optional[float] = None
    
    # Cost impact
    estimated_cost_impact: Optional[float] = None
    
    # Status
    is_resolved: bool = False
    
    # Metadata
    created_at: datetime = Field(default_factory=datetime.utcnow)


# =============================================================================
# CHANGE EVENT
# =============================================================================

class ChangeEvent(BaseModel):
    """
    Deployment or code change event from GitHub.
    
    Used for blame engine correlation.
    """
    event_id: UUID = Field(default_factory=uuid4)
    tenant_id: UUID
    
    # Identity
    source: VendorSource = VendorSource.GITHUB
    vendor_event_id: str
    
    # Change details
    repository: str
    branch: str
    commit_sha: str
    commit_message: Optional[str] = None
    author: Optional[str] = None
    
    # Timing
    timestamp: datetime
    
    # Affected services (inferred or tagged)
    affected_services: list[str] = Field(default_factory=list)
    
    # Files changed (for service matching)
    files_changed: list[str] = Field(default_factory=list)
    
    # Deploy type
    deploy_type: Optional[str] = None  # "deploy", "rollback", "hotfix"
    
    # Metadata
    created_at: datetime = Field(default_factory=datetime.utcnow)


# =============================================================================
# CHANGE SUSPECT (Blame Engine Output)
# =============================================================================

class ChangeSuspect(BaseModel):
    """
    Potential cause of an incident.
    
    We output SUSPECTS, not VERDICTS.
    This avoids legal + trust issues.
    """
    suspect_id: UUID = Field(default_factory=uuid4)
    tenant_id: UUID
    
    # Links
    incident_id: UUID
    change_event_id: UUID
    
    # Ranking
    rank: int  # 1 = most likely
    score: float  # 0.0 - 1.0
    
    # Evidence
    reasons: list[str] = Field(default_factory=list)
    # e.g., ["service_overlap", "time_proximity", "file_path_match"]
    
    # Metadata
    created_at: datetime = Field(default_factory=datetime.utcnow)


# =============================================================================
# DATA FRESHNESS
# =============================================================================

class DataFreshness(BaseModel):
    """
    Health status of a data source.
    
    We never say "broken".
    We say "stale with context."
    """
    tenant_id: UUID
    source: VendorSource
    
    # Status
    status: FreshnessStatus
    last_successful_sync: Optional[datetime] = None
    
    # Reason (if not healthy)
    reason: Optional[str] = None
    # e.g., "rate_limited", "auth_failed", "api_error"
    
    # Metadata
    updated_at: datetime = Field(default_factory=datetime.utcnow)
