"""
Redis Infrastructure

Handles:
- Per-tenant queues
- Rate limiting (token bucket)
- Data freshness state
- Caching
"""

import json
from datetime import datetime, timedelta
from typing import Optional, Any
from uuid import UUID

import redis.asyncio as redis

from app.core.config import get_settings
from app.core.constants import FreshnessStatus, VendorSource

settings = get_settings()

# Redis client
redis_client: Optional[redis.Redis] = None


async def init_redis() -> redis.Redis:
    """Initialize Redis connection."""
    global redis_client
    redis_client = redis.from_url(
        settings.redis_url,
        encoding="utf-8",
        decode_responses=True,
    )
    return redis_client


async def close_redis() -> None:
    """Close Redis connection."""
    global redis_client
    if redis_client:
        await redis_client.close()


def get_redis() -> redis.Redis:
    """Get Redis client."""
    if redis_client is None:
        raise RuntimeError("Redis not initialized")
    return redis_client


# =============================================================================
# RATE LIMITING (Token Bucket)
# =============================================================================

class TenantRateLimiter:
    """
    Per-tenant rate limiting using token bucket algorithm.
    
    Each tenant has its own API budget.
    No tenant can starve another.
    """
    
    def __init__(self, tenant_id: UUID, tokens_per_minute: int = 300):
        self.tenant_id = str(tenant_id)
        self.tokens_per_minute = tokens_per_minute
        self.key = f"rate_limit:{self.tenant_id}"
    
    async def allow(self) -> bool:
        """Check if request is allowed and consume token."""
        r = get_redis()
        
        # Get current tokens
        data = await r.get(self.key)
        
        if data is None:
            # Initialize bucket
            tokens = self.tokens_per_minute - 1
            await r.setex(self.key, 60, str(tokens))
            return True
        
        tokens = int(data)
        
        if tokens > 0:
            await r.decr(self.key)
            return True
        
        return False
    
    async def get_remaining(self) -> int:
        """Get remaining tokens."""
        r = get_redis()
        data = await r.get(self.key)
        return int(data) if data else self.tokens_per_minute


# =============================================================================
# DATA FRESHNESS STATE
# =============================================================================

class FreshnessTracker:
    """
    Track data source health per tenant.
    
    We never say "broken".
    We say "stale with context."
    """
    
    KEY_PREFIX = "freshness"
    
    @staticmethod
    def _key(tenant_id: UUID, source: VendorSource) -> str:
        return f"{FreshnessTracker.KEY_PREFIX}:{tenant_id}:{source.value}"
    
    @classmethod
    async def update(
        cls,
        tenant_id: UUID,
        source: VendorSource,
        status: FreshnessStatus,
        reason: Optional[str] = None,
    ) -> None:
        """Update freshness status."""
        r = get_redis()
        
        data = {
            "status": status.value,
            "last_sync": datetime.utcnow().isoformat(),
            "reason": reason,
        }
        
        await r.set(cls._key(tenant_id, source), json.dumps(data))
    
    @classmethod
    async def get(
        cls,
        tenant_id: UUID,
        source: VendorSource,
    ) -> dict:
        """Get freshness status."""
        r = get_redis()
        
        data = await r.get(cls._key(tenant_id, source))
        
        if data is None:
            return {
                "status": FreshnessStatus.STALE.value,
                "last_sync": None,
                "reason": "never_synced",
            }
        
        return json.loads(data)
    
    @classmethod
    async def mark_success(cls, tenant_id: UUID, source: VendorSource) -> None:
        """Mark successful sync."""
        await cls.update(tenant_id, source, FreshnessStatus.HEALTHY)
    
    @classmethod
    async def mark_degraded(
        cls,
        tenant_id: UUID,
        source: VendorSource,
        reason: str,
    ) -> None:
        """Mark degraded state."""
        await cls.update(tenant_id, source, FreshnessStatus.DEGRADED, reason)
    
    @classmethod
    async def mark_stale(
        cls,
        tenant_id: UUID,
        source: VendorSource,
        reason: str,
    ) -> None:
        """Mark stale state."""
        await cls.update(tenant_id, source, FreshnessStatus.STALE, reason)


# =============================================================================
# INGESTION QUEUE
# =============================================================================

class IngestionQueue:
    """
    Per-tenant ingestion queue using Redis Streams.
    
    Each tenant has:
    - its own queue
    - its own failure state
    """
    
    STREAM_PREFIX = "ingest_queue"
    
    @staticmethod
    def _stream_key(tenant_id: UUID, source: VendorSource) -> str:
        return f"{IngestionQueue.STREAM_PREFIX}:{tenant_id}:{source.value}"
    
    @classmethod
    async def enqueue(
        cls,
        tenant_id: UUID,
        source: VendorSource,
        data: dict,
    ) -> str:
        """Add item to ingestion queue."""
        r = get_redis()
        
        message_id = await r.xadd(
            cls._stream_key(tenant_id, source),
            {"data": json.dumps(data)},
        )
        
        return message_id
    
    @classmethod
    async def dequeue(
        cls,
        tenant_id: UUID,
        source: VendorSource,
        count: int = 10,
    ) -> list[tuple[str, dict]]:
        """Get items from queue."""
        r = get_redis()
        
        messages = await r.xread(
            {cls._stream_key(tenant_id, source): "0"},
            count=count,
        )
        
        if not messages:
            return []
        
        result = []
        for stream_name, stream_messages in messages:
            for msg_id, msg_data in stream_messages:
                result.append((msg_id, json.loads(msg_data["data"])))
        
        return result
    
    @classmethod
    async def ack(
        cls,
        tenant_id: UUID,
        source: VendorSource,
        message_id: str,
    ) -> None:
        """Acknowledge processed message."""
        r = get_redis()
        await r.xdel(cls._stream_key(tenant_id, source), message_id)


# =============================================================================
# SIMPLE CACHE
# =============================================================================

class Cache:
    """Simple key-value cache for hot data."""
    
    PREFIX = "cache"
    DEFAULT_TTL = 300  # 5 minutes
    
    @classmethod
    async def get(cls, key: str) -> Optional[Any]:
        """Get cached value."""
        r = get_redis()
        data = await r.get(f"{cls.PREFIX}:{key}")
        return json.loads(data) if data else None
    
    @classmethod
    async def set(
        cls,
        key: str,
        value: Any,
        ttl: int = DEFAULT_TTL,
    ) -> None:
        """Set cached value."""
        r = get_redis()
        await r.setex(f"{cls.PREFIX}:{key}", ttl, json.dumps(value))
    
    @classmethod
    async def delete(cls, key: str) -> None:
        """Delete cached value."""
        r = get_redis()
        await r.delete(f"{cls.PREFIX}:{key}")
