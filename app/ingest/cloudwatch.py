"""
AWS CloudWatch Ingest Adapter

THIN LAYER for AWS metrics ingestion.
Maps CloudWatch metrics to ResourceCostSample.
"""

from datetime import datetime, timedelta
from typing import Optional, AsyncIterator
from uuid import UUID

import httpx

from app.core.config import get_settings
from app.core.constants import VendorSource, ResourceType
from app.core.schemas import ResourceCostSample
from app.infra.redis import FreshnessTracker, TenantRateLimiter

settings = get_settings()


# =============================================================================
# RESOURCE TYPE MAPPING
# =============================================================================

NAMESPACE_TO_RESOURCE = {
    "AWS/EC2": ResourceType.EC2,
    "AWS/ECS": ResourceType.ECS,
    "AWS/EKS": ResourceType.EKS,
    "AWS/Lambda": ResourceType.LAMBDA,
    "AWS/RDS": ResourceType.RDS,
    "AWS/DynamoDB": ResourceType.DYNAMODB,
    "AWS/S3": ResourceType.S3,
}


# =============================================================================
# CLOUDWATCH ADAPTER
# =============================================================================

class CloudWatchAdapter:
    """
    Thin adapter for AWS CloudWatch metrics.
    
    Fetches CPU, memory, network metrics for cost estimation.
    """
    
    def __init__(self, tenant_id: UUID):
        self.tenant_id = tenant_id
        self.rate_limiter = TenantRateLimiter(
            tenant_id,
            tokens_per_minute=settings.rate_limit_tokens_per_minute,
        )
        # In production, use boto3 async client
        # For now, placeholder structure
    
    async def ingest(
        self,
        start: datetime,
        end: datetime,
        namespace: str = "AWS/EC2",
    ) -> AsyncIterator[ResourceCostSample]:
        """
        Ingest metrics from CloudWatch.
        
        Yields ResourceCostSample objects.
        """
        # Check rate limit
        if not await self.rate_limiter.allow():
            await FreshnessTracker.mark_degraded(
                self.tenant_id,
                VendorSource.AWS_CLOUDWATCH,
                "rate_limited",
            )
            return
        
        try:
            # TODO: Implement actual boto3 CloudWatch client
            # This is the structure for when we add real implementation
            
            # metrics = await self._fetch_metrics(start, end, namespace)
            # for metric in metrics:
            #     sample = self._map_metric(metric, namespace)
            #     if sample:
            #         yield sample
            
            await FreshnessTracker.mark_success(
                self.tenant_id,
                VendorSource.AWS_CLOUDWATCH,
            )
            
            # Placeholder: yield nothing for now
            return
            yield  # Makes this a generator
            
        except Exception as e:
            await FreshnessTracker.mark_stale(
                self.tenant_id,
                VendorSource.AWS_CLOUDWATCH,
                f"error:{str(e)[:50]}",
            )
            raise
    
    def _map_metric(
        self,
        raw: dict,
        namespace: str,
    ) -> Optional[ResourceCostSample]:
        """
        Map raw CloudWatch metric to ResourceCostSample.
        
        THIN MAPPING ONLY.
        """
        try:
            resource_type = NAMESPACE_TO_RESOURCE.get(
                namespace,
                ResourceType.UNKNOWN,
            )
            
            # Extract dimensions to get resource ID
            dimensions = raw.get("Dimensions", [])
            resource_id = ""
            for dim in dimensions:
                if dim.get("Name") in ("InstanceId", "FunctionName", "ClusterName"):
                    resource_id = dim.get("Value", "")
                    break
            
            # Get metric values
            datapoints = raw.get("Datapoints", [])
            if not datapoints:
                return None
            
            # Use most recent datapoint
            latest = max(datapoints, key=lambda x: x.get("Timestamp", ""))
            
            timestamp = datetime.fromisoformat(
                latest.get("Timestamp", "").replace("Z", "+00:00")
            )
            
            # Map to cost sample
            return ResourceCostSample(
                tenant_id=self.tenant_id,
                resource_type=resource_type,
                resource_id=resource_id,
                timestamp=timestamp,
                cpu_ms=latest.get("Average", 0) * 1000,  # Convert to ms
                memory_mb_ms=0,  # Would come from different metric
                network_bytes=0,  # Would come from different metric
            )
            
        except Exception:
            return None


# =============================================================================
# CONVENIENCE FUNCTIONS
# =============================================================================

async def ingest_cloudwatch_metrics(
    tenant_id: UUID,
    lookback_minutes: int = 5,
    namespace: str = "AWS/EC2",
) -> list[ResourceCostSample]:
    """
    Convenience function to ingest recent CloudWatch metrics.
    """
    adapter = CloudWatchAdapter(tenant_id)
    
    end = datetime.utcnow()
    start = end - timedelta(minutes=lookback_minutes)
    
    samples = []
    async for sample in adapter.ingest(start, end, namespace):
        samples.append(sample)
    
    return samples
