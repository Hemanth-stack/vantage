"""
Datadog Ingest Adapter

THIN LAYER - does only three things:
- fetch
- lightly map
- timestamp

NO joins. NO heuristics. NO assumptions.
Adapters must be replaceable.
"""

from datetime import datetime, timedelta
from typing import Optional, AsyncIterator
from uuid import UUID

import httpx

from app.core.config import get_settings
from app.core.constants import VendorSource, ExecutionStatus
from app.core.schemas import ExecutionSpan
from app.infra.redis import FreshnessTracker, TenantRateLimiter

settings = get_settings()


# =============================================================================
# DATADOG API CLIENT
# =============================================================================

class DatadogClient:
    """
    Low-level Datadog API client.
    
    Handles authentication and basic requests.
    """
    
    BASE_URL = "https://api.{site}/api/v2"
    
    def __init__(
        self,
        api_key: str,
        app_key: str,
        site: str = "datadoghq.com",
    ):
        self.api_key = api_key
        self.app_key = app_key
        self.base_url = self.BASE_URL.format(site=site)
        self._client: Optional[httpx.AsyncClient] = None
    
    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                headers={
                    "DD-API-KEY": self.api_key,
                    "DD-APPLICATION-KEY": self.app_key,
                    "Content-Type": "application/json",
                },
                timeout=30.0,
            )
        return self._client
    
    async def close(self) -> None:
        if self._client:
            await self._client.aclose()
            self._client = None
    
    async def get_traces(
        self,
        start: datetime,
        end: datetime,
        service: Optional[str] = None,
        limit: int = 1000,
    ) -> list[dict]:
        """
        Fetch traces from Datadog APM.
        
        Returns raw span data.
        """
        client = await self._get_client()
        
        # Build query
        query = f"@_top_level:1"
        if service:
            query += f" service:{service}"
        
        params = {
            "filter[query]": query,
            "filter[from]": start.isoformat() + "Z",
            "filter[to]": end.isoformat() + "Z",
            "page[limit]": limit,
        }
        
        response = await client.get("/spans/events/search", params=params)
        response.raise_for_status()
        
        data = response.json()
        return data.get("data", [])
    
    async def get_services(self) -> list[str]:
        """Get list of services from Datadog."""
        client = await self._get_client()
        
        response = await client.get("/services")
        response.raise_for_status()
        
        data = response.json()
        return [s.get("attributes", {}).get("name") for s in data.get("data", [])]


# =============================================================================
# DATADOG ADAPTER
# =============================================================================

class DatadogAdapter:
    """
    Thin adapter for Datadog trace ingestion.
    
    Converts raw Datadog spans to normalized ExecutionSpan.
    """
    
    def __init__(self, tenant_id: UUID):
        self.tenant_id = tenant_id
        self.client = DatadogClient(
            api_key=settings.datadog_api_key,
            app_key=settings.datadog_app_key,
            site=settings.datadog_site,
        )
        self.rate_limiter = TenantRateLimiter(
            tenant_id,
            tokens_per_minute=settings.rate_limit_tokens_per_minute,
        )
    
    async def ingest(
        self,
        start: datetime,
        end: datetime,
        service: Optional[str] = None,
    ) -> AsyncIterator[ExecutionSpan]:
        """
        Ingest traces from Datadog.
        
        Yields normalized ExecutionSpan objects.
        """
        # Check rate limit
        if not await self.rate_limiter.allow():
            await FreshnessTracker.mark_degraded(
                self.tenant_id,
                VendorSource.DATADOG,
                "rate_limited",
            )
            return
        
        try:
            raw_spans = await self.client.get_traces(start, end, service)
            
            for raw in raw_spans:
                span = self._map_span(raw)
                if span:
                    yield span
            
            await FreshnessTracker.mark_success(
                self.tenant_id,
                VendorSource.DATADOG,
            )
            
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 429:
                await FreshnessTracker.mark_degraded(
                    self.tenant_id,
                    VendorSource.DATADOG,
                    "rate_limited",
                )
            elif e.response.status_code in (401, 403):
                await FreshnessTracker.mark_stale(
                    self.tenant_id,
                    VendorSource.DATADOG,
                    "auth_failed",
                )
            else:
                await FreshnessTracker.mark_stale(
                    self.tenant_id,
                    VendorSource.DATADOG,
                    f"api_error:{e.response.status_code}",
                )
            raise
        
        except Exception as e:
            await FreshnessTracker.mark_stale(
                self.tenant_id,
                VendorSource.DATADOG,
                f"error:{str(e)[:50]}",
            )
            raise
    
    def _map_span(self, raw: dict) -> Optional[ExecutionSpan]:
        """
        Map raw Datadog span to ExecutionSpan.
        
        THIN MAPPING ONLY:
        - No joins
        - No heuristics
        - No assumptions
        """
        try:
            attrs = raw.get("attributes", {})
            
            # Extract core fields
            vendor_span_id = attrs.get("span_id", "")
            trace_id = attrs.get("trace_id")
            service = attrs.get("service", "unknown")
            resource = attrs.get("resource", "")
            
            # Timing
            start_ns = attrs.get("start", 0)
            duration_ns = attrs.get("duration", 0)
            
            start_time = datetime.utcfromtimestamp(start_ns / 1e9)
            duration_ms = duration_ns / 1e6
            
            # Status
            error = attrs.get("error", 0)
            status = ExecutionStatus.ERROR if error else ExecutionStatus.OK
            error_msg = attrs.get("meta", {}).get("error.message") if error else None
            
            return ExecutionSpan(
                tenant_id=self.tenant_id,
                vendor=VendorSource.DATADOG,
                vendor_span_id=str(vendor_span_id),
                trace_id=str(trace_id) if trace_id else None,
                parent_span_id=attrs.get("parent_id"),
                service=service,
                operation=resource,
                start_time=start_time,
                duration_ms=duration_ms,
                status=status,
                error_message=error_msg,
            )
            
        except Exception:
            # Never fail on bad data
            return None
    
    async def close(self) -> None:
        await self.client.close()


# =============================================================================
# CONVENIENCE FUNCTIONS
# =============================================================================

async def ingest_datadog_traces(
    tenant_id: UUID,
    lookback_minutes: int = 5,
    service: Optional[str] = None,
) -> list[ExecutionSpan]:
    """
    Convenience function to ingest recent Datadog traces.
    
    Args:
        tenant_id: Tenant UUID
        lookback_minutes: How far back to fetch
        service: Optional service filter
    
    Returns:
        List of normalized ExecutionSpan objects
    """
    adapter = DatadogAdapter(tenant_id)
    
    try:
        end = datetime.utcnow()
        start = end - timedelta(minutes=lookback_minutes)
        
        spans = []
        async for span in adapter.ingest(start, end, service):
            spans.append(span)
        
        return spans
    finally:
        await adapter.close()
