"""
Core Constants

Hardcoded values for V1. Tune with real data before making configurable.
"""

from enum import Enum


# =============================================================================
# CONFIDENCE SCORES (DO NOT MAKE CONFIGURABLE IN V1)
# =============================================================================

class ConfidenceScores:
    """
    Confidence thresholds for correlation logic.
    
    These are hardcoded because:
    1. We need real data before tuning
    2. Configurability creates fake flexibility
    3. Customers don't know what "0.82 vs 0.78" means yet
    """
    TRACE_MATCH = 0.95      # trace_id direct match
    TIME_OVERLAP = 0.75     # resource + time window correlation
    METRIC_INFER = 0.60     # metric-only inference
    
    MINIMUM_ACTIONABLE = 0.65  # Below this, show as "low confidence"


# =============================================================================
# DATA FRESHNESS
# =============================================================================

class FreshnessStatus(str, Enum):
    """Data source health status."""
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    STALE = "stale"


class FreshnessThresholds:
    """Minutes before status degrades."""
    HEALTHY_MAX_MINUTES = 10
    DEGRADED_MAX_MINUTES = 30
    # Beyond 30 minutes = stale


# =============================================================================
# RESOURCE TYPES
# =============================================================================

class ResourceType(str, Enum):
    """Normalized resource types across cloud providers."""
    EC2 = "ec2"
    ECS = "ecs"
    EKS = "eks"
    LAMBDA = "lambda"
    RDS = "rds"
    DYNAMODB = "dynamodb"
    S3 = "s3"
    POD = "pod"
    CONTAINER = "container"
    UNKNOWN = "unknown"


# =============================================================================
# EXECUTION STATUS
# =============================================================================

class ExecutionStatus(str, Enum):
    """Span/request outcome."""
    OK = "ok"
    ERROR = "error"
    TIMEOUT = "timeout"


# =============================================================================
# ENVIRONMENTS
# =============================================================================

class Environment(str, Enum):
    """Deployment environments."""
    PRODUCTION = "prod"
    STAGING = "staging"
    DEVELOPMENT = "dev"


# =============================================================================
# CLOUD PROVIDERS
# =============================================================================

class CloudProvider(str, Enum):
    """Supported cloud providers."""
    AWS = "aws"
    GCP = "gcp"  # V2
    AZURE = "azure"  # V2


# =============================================================================
# VENDOR SOURCES
# =============================================================================

class VendorSource(str, Enum):
    """Integration sources."""
    DATADOG = "datadog"
    AWS_CLOUDWATCH = "aws_cloudwatch"
    AWS_COST_EXPLORER = "aws_cost_explorer"
    GITHUB = "github"


# =============================================================================
# INCIDENT DETECTION
# =============================================================================

class IncidentThresholds:
    """Spike detection thresholds."""
    BASELINE_WINDOW_MINUTES = 30
    SPIKE_MULTIPLIER = 2.5  # 2.5x baseline = incident
    MIN_SAMPLE_SIZE = 10  # Minimum data points for baseline


# =============================================================================
# CHANGE CORRELATION
# =============================================================================

class ChangeCorrelationWindow:
    """Time window for correlating changes to incidents."""
    MINUTES_BEFORE = 15
    MINUTES_AFTER = 5
    MAX_SUSPECTS = 3
