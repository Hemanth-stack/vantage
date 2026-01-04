"""
SQLAlchemy Database Models

All tables use tenant_id as the first column in composite primary keys.
This ensures proper isolation and enables future sharding.
"""

from datetime import datetime
from uuid import uuid4
from sqlalchemy import (
    Column,
    String,
    Float,
    Integer,
    Boolean,
    DateTime,
    Text,
    ForeignKey,
    Index,
    Enum as SQLEnum,
)
from sqlalchemy.dialects.postgresql import UUID, ARRAY
from sqlalchemy.orm import declarative_base, relationship

from app.core.constants import (
    Environment,
    CloudProvider,
    VendorSource,
    ResourceType,
    ExecutionStatus,
    FreshnessStatus,
)

Base = declarative_base()


# =============================================================================
# TENANT
# =============================================================================

class Tenant(Base):
    """Multi-tenant root entity."""
    
    __tablename__ = "tenants"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    name = Column(String(255), nullable=False)
    slug = Column(String(100), unique=True, nullable=False)
    
    # Settings
    environment = Column(SQLEnum(Environment), default=Environment.PRODUCTION)
    region = Column(String(50), default="us-east-1")
    cloud_provider = Column(SQLEnum(CloudProvider), default=CloudProvider.AWS)
    
    # API Access
    api_key_hash = Column(String(255), nullable=True)
    
    # Status
    is_active = Column(Boolean, default=True)
    
    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relationships
    execution_flows = relationship("ExecutionFlowModel", back_populates="tenant")
    execution_spans = relationship("ExecutionSpanModel", back_populates="tenant")


# =============================================================================
# EXECUTION FLOW
# =============================================================================

class ExecutionFlowModel(Base):
    """Normalized business flow entity."""
    
    __tablename__ = "execution_flows"
    
    # Composite primary key with tenant_id first
    tenant_id = Column(
        UUID(as_uuid=True), 
        ForeignKey("tenants.id", ondelete="CASCADE"),
        primary_key=True
    )
    flow_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    
    # Identity
    canonical_name = Column(String(255), nullable=False)
    normalized_path = Column(String(1000), nullable=False)
    
    # Aliases stored as array
    aliases = Column(ARRAY(String), default=[])
    
    # Confidence
    confidence = Column(Float, default=0.92)
    
    # Stats
    first_seen = Column(DateTime, default=datetime.utcnow)
    last_seen = Column(DateTime, default=datetime.utcnow)
    total_requests = Column(Integer, default=0)
    
    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relationships
    tenant = relationship("Tenant", back_populates="execution_flows")
    bundles = relationship("ExecutionPathBundleModel", back_populates="flow")
    
    __table_args__ = (
        Index("ix_execution_flows_tenant_path", "tenant_id", "normalized_path"),
        Index("ix_execution_flows_tenant_name", "tenant_id", "canonical_name"),
    )


# =============================================================================
# EXECUTION SPAN (Short-lived, compacted)
# =============================================================================

class ExecutionSpanModel(Base):
    """Raw execution span, retained 24-48 hours."""
    
    __tablename__ = "execution_spans"
    
    # Composite primary key
    tenant_id = Column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        primary_key=True
    )
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    
    # Correlation
    flow_id = Column(UUID(as_uuid=True), nullable=True)
    trace_id = Column(String(64), nullable=True)
    parent_span_id = Column(String(64), nullable=True)
    
    # Vendor
    vendor = Column(SQLEnum(VendorSource), nullable=False)
    vendor_span_id = Column(String(255), nullable=False)
    
    # Identity
    service = Column(String(255), nullable=False)
    operation = Column(String(500), nullable=False)
    
    # Timing
    start_time = Column(DateTime, nullable=False)
    duration_ms = Column(Float, nullable=False)
    
    # Outcome
    status = Column(SQLEnum(ExecutionStatus), default=ExecutionStatus.OK)
    error_message = Column(Text, nullable=True)
    
    # Confidence
    confidence = Column(Float, default=0.95)
    
    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    
    # Relationships
    tenant = relationship("Tenant", back_populates="execution_spans")
    
    __table_args__ = (
        Index("ix_execution_spans_tenant_time", "tenant_id", "start_time"),
        Index("ix_execution_spans_tenant_service", "tenant_id", "service"),
        Index("ix_execution_spans_tenant_trace", "tenant_id", "trace_id"),
        Index("ix_execution_spans_created", "created_at"),  # For cleanup
    )


# =============================================================================
# EXECUTION PATH BUNDLE (Core aggregated entity)
# =============================================================================

class ExecutionPathBundleModel(Base):
    """Aggregated execution data over time window."""
    
    __tablename__ = "execution_path_bundles"
    
    # Composite primary key
    tenant_id = Column(UUID(as_uuid=True), primary_key=True)
    bundle_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    
    # Environment
    environment = Column(SQLEnum(Environment), default=Environment.PRODUCTION)
    
    # Flow link
    flow_id = Column(UUID(as_uuid=True), nullable=False)
    
    # Time window
    time_window_start = Column(DateTime, nullable=False)
    time_window_end = Column(DateTime, nullable=False)
    
    # Metrics
    total_requests = Column(Integer, default=0)
    error_count = Column(Integer, default=0)
    error_rate = Column(Float, default=0.0)
    
    # Latency
    p50_latency_ms = Column(Float, default=0.0)
    p95_latency_ms = Column(Float, default=0.0)
    p99_latency_ms = Column(Float, default=0.0)
    
    # Cost
    estimated_cost = Column(Float, default=0.0)
    
    # Confidence
    confidence = Column(Float, default=0.0)
    
    # Contributors
    top_contributors = Column(ARRAY(String), default=[])
    
    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    
    # Relationships
    flow = relationship("ExecutionFlowModel", back_populates="bundles",
                        foreign_keys=[tenant_id, flow_id],
                        primaryjoin="and_(ExecutionPathBundleModel.tenant_id==ExecutionFlowModel.tenant_id, "
                                    "ExecutionPathBundleModel.flow_id==ExecutionFlowModel.flow_id)")
    
    __table_args__ = (
        Index("ix_bundles_tenant_time", "tenant_id", "time_window_start"),
        Index("ix_bundles_tenant_flow", "tenant_id", "flow_id"),
    )


# =============================================================================
# RESOURCE COST SAMPLE
# =============================================================================

class ResourceCostSampleModel(Base):
    """Cloud resource cost metrics."""
    
    __tablename__ = "resource_cost_samples"
    
    # Composite primary key
    tenant_id = Column(UUID(as_uuid=True), primary_key=True)
    sample_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    
    # Resource identity
    resource_type = Column(SQLEnum(ResourceType), nullable=False)
    resource_id = Column(String(255), nullable=False)
    service = Column(String(255), nullable=True)
    
    # Timing
    timestamp = Column(DateTime, nullable=False)
    
    # Metrics
    cpu_ms = Column(Float, default=0.0)
    memory_mb_ms = Column(Float, default=0.0)
    network_bytes = Column(Float, default=0.0)
    
    # Cost
    estimated_cost = Column(Float, default=0.0)
    
    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    
    __table_args__ = (
        Index("ix_cost_samples_tenant_time", "tenant_id", "timestamp"),
        Index("ix_cost_samples_tenant_resource", "tenant_id", "resource_id"),
    )


# =============================================================================
# COST ATTRIBUTION
# =============================================================================

class CostAttributionModel(Base):
    """Attributed cost to execution flow."""
    
    __tablename__ = "cost_attributions"
    
    # Composite primary key
    tenant_id = Column(UUID(as_uuid=True), primary_key=True)
    attribution_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    
    # Target
    flow_id = Column(UUID(as_uuid=True), nullable=False)
    
    # Time window
    time_window_start = Column(DateTime, nullable=False)
    time_window_end = Column(DateTime, nullable=False)
    
    # Cost
    estimated_cost = Column(Float, default=0.0)
    
    # Confidence
    confidence = Column(Float, default=0.0)
    
    # Contributors
    contributors = Column(ARRAY(String), default=[])
    
    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    
    __table_args__ = (
        Index("ix_attributions_tenant_flow", "tenant_id", "flow_id"),
        Index("ix_attributions_tenant_time", "tenant_id", "time_window_start"),
    )


# =============================================================================
# INCIDENT WINDOW
# =============================================================================

class IncidentWindowModel(Base):
    """Detected incident/anomaly."""
    
    __tablename__ = "incident_windows"
    
    # Composite primary key
    tenant_id = Column(UUID(as_uuid=True), primary_key=True)
    incident_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    
    # Timing
    start_time = Column(DateTime, nullable=False)
    end_time = Column(DateTime, nullable=True)
    duration_minutes = Column(Float, nullable=True)
    
    # Scope
    affected_services = Column(ARRAY(String), default=[])
    affected_flows = Column(ARRAY(UUID(as_uuid=True)), default=[])
    
    # Metrics
    error_rate_spike = Column(Float, nullable=True)
    latency_spike_ms = Column(Float, nullable=True)
    baseline_error_rate = Column(Float, nullable=True)
    baseline_latency_ms = Column(Float, nullable=True)
    
    # Cost impact
    estimated_cost_impact = Column(Float, nullable=True)
    
    # Status
    is_resolved = Column(Boolean, default=False)
    
    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    
    __table_args__ = (
        Index("ix_incidents_tenant_time", "tenant_id", "start_time"),
    )


# =============================================================================
# CHANGE EVENT
# =============================================================================

class ChangeEventModel(Base):
    """Deployment/code change from GitHub."""
    
    __tablename__ = "change_events"
    
    # Composite primary key
    tenant_id = Column(UUID(as_uuid=True), primary_key=True)
    event_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    
    # Vendor
    source = Column(SQLEnum(VendorSource), default=VendorSource.GITHUB)
    vendor_event_id = Column(String(255), nullable=False)
    
    # Change details
    repository = Column(String(500), nullable=False)
    branch = Column(String(255), nullable=False)
    commit_sha = Column(String(64), nullable=False)
    commit_message = Column(Text, nullable=True)
    author = Column(String(255), nullable=True)
    
    # Timing
    timestamp = Column(DateTime, nullable=False)
    
    # Affected services
    affected_services = Column(ARRAY(String), default=[])
    files_changed = Column(ARRAY(String), default=[])
    
    # Deploy type
    deploy_type = Column(String(50), nullable=True)
    
    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    
    __table_args__ = (
        Index("ix_changes_tenant_time", "tenant_id", "timestamp"),
    )


# =============================================================================
# CHANGE SUSPECT
# =============================================================================

class ChangeSuspectModel(Base):
    """Potential cause of incident."""
    
    __tablename__ = "change_suspects"
    
    # Composite primary key
    tenant_id = Column(UUID(as_uuid=True), primary_key=True)
    suspect_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    
    # Links
    incident_id = Column(UUID(as_uuid=True), nullable=False)
    change_event_id = Column(UUID(as_uuid=True), nullable=False)
    
    # Ranking
    rank = Column(Integer, nullable=False)
    score = Column(Float, nullable=False)
    
    # Evidence
    reasons = Column(ARRAY(String), default=[])
    
    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    
    __table_args__ = (
        Index("ix_suspects_tenant_incident", "tenant_id", "incident_id"),
    )


# =============================================================================
# DATA FRESHNESS
# =============================================================================

class DataFreshnessModel(Base):
    """Data source health status."""
    
    __tablename__ = "data_freshness"
    
    # Composite primary key
    tenant_id = Column(UUID(as_uuid=True), primary_key=True)
    source = Column(SQLEnum(VendorSource), primary_key=True)
    
    # Status
    status = Column(SQLEnum(FreshnessStatus), default=FreshnessStatus.HEALTHY)
    last_successful_sync = Column(DateTime, nullable=True)
    
    # Reason
    reason = Column(String(255), nullable=True)
    
    # Timestamps
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
