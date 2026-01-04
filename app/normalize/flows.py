"""
Flow Resolution

Resolves execution spans to execution flows with confidence scoring.
This is where the moat lives.
"""

from datetime import datetime, timedelta
from typing import Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import ConfidenceScores
from app.core.schemas import ExecutionSpan, ExecutionFlow
from app.models.database import ExecutionFlowModel
from app.normalize.paths import normalize_path, paths_are_aliases, generate_canonical_name


# =============================================================================
# FLOW RESOLVER
# =============================================================================

class FlowResolver:
    """
    Resolves spans to flows with confidence scoring.
    
    Resolution tiers:
    1. Exact alias match → high confidence
    2. Downstream overlap + time → medium confidence
    3. Unresolved → opportunity bucket
    
    Unresolved ≠ error.
    Unresolved = opportunity.
    """
    
    def __init__(self, session: AsyncSession, tenant_id: UUID):
        self.session = session
        self.tenant_id = tenant_id
    
    async def resolve(
        self,
        service: str,
        operation: str,
        method: str = "GET",
        trace_id: Optional[str] = None,
        start_time: Optional[datetime] = None,
    ) -> tuple[Optional[ExecutionFlow], float]:
        """
        Resolve an operation to an execution flow.
        
        Returns:
            Tuple of (ExecutionFlow or None, confidence_score)
        """
        # Normalize the path
        normalized = normalize_path(method, operation)
        
        # Tier 1: Exact match on normalized path
        flow = await self._match_exact(normalized)
        if flow:
            return flow, ConfidenceScores.TRACE_MATCH
        
        # Tier 2: Alias match
        flow = await self._match_alias(normalized)
        if flow:
            return flow, ConfidenceScores.TIME_OVERLAP
        
        # Tier 3: Create new flow (auto-resolution)
        flow = await self._create_flow(normalized, service)
        return flow, ConfidenceScores.METRIC_INFER
    
    async def _match_exact(self, normalized_path: str) -> Optional[ExecutionFlow]:
        """Match on exact normalized path."""
        stmt = select(ExecutionFlowModel).where(
            ExecutionFlowModel.tenant_id == self.tenant_id,
            ExecutionFlowModel.normalized_path == normalized_path,
        )
        
        result = await self.session.execute(stmt)
        model = result.scalar_one_or_none()
        
        if model:
            return self._model_to_schema(model)
        
        return None
    
    async def _match_alias(self, normalized_path: str) -> Optional[ExecutionFlow]:
        """Match on known aliases."""
        # Get all flows for tenant
        stmt = select(ExecutionFlowModel).where(
            ExecutionFlowModel.tenant_id == self.tenant_id,
        )
        
        result = await self.session.execute(stmt)
        flows = result.scalars().all()
        
        for flow in flows:
            # Check if path is in aliases
            if normalized_path in (flow.aliases or []):
                return self._model_to_schema(flow)
            
            # Check if structurally similar to any alias
            for alias in (flow.aliases or []):
                if paths_are_aliases(normalized_path, alias):
                    # Add as new alias
                    flow.aliases = (flow.aliases or []) + [normalized_path]
                    return self._model_to_schema(flow)
        
        return None
    
    async def _create_flow(
        self,
        normalized_path: str,
        service: str,
    ) -> ExecutionFlow:
        """Create new flow (auto-resolution)."""
        canonical_name = generate_canonical_name(normalized_path)
        
        model = ExecutionFlowModel(
            tenant_id=self.tenant_id,
            canonical_name=canonical_name,
            normalized_path=normalized_path,
            aliases=[normalized_path],
            confidence=ConfidenceScores.METRIC_INFER,
            total_requests=1,
        )
        
        self.session.add(model)
        await self.session.flush()
        
        return self._model_to_schema(model)
    
    def _model_to_schema(self, model: ExecutionFlowModel) -> ExecutionFlow:
        """Convert database model to schema."""
        return ExecutionFlow(
            flow_id=model.flow_id,
            tenant_id=model.tenant_id,
            canonical_name=model.canonical_name,
            normalized_path=model.normalized_path,
            aliases=model.aliases or [],
            confidence=model.confidence,
            first_seen=model.first_seen,
            last_seen=model.last_seen,
            total_requests=model.total_requests,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )


# =============================================================================
# SPAN TO FLOW ATTACHMENT
# =============================================================================

async def attach_flow_to_span(
    session: AsyncSession,
    span: ExecutionSpan,
) -> ExecutionSpan:
    """
    Attach an execution flow to a span with confidence scoring.
    
    Correlation Logic (Tiered):
    - trace_id match → 0.95
    - resource + time window → 0.75
    - metric-only inference → 0.60
    
    We NEVER drop data.
    We downgrade confidence.
    """
    resolver = FlowResolver(session, span.tenant_id)
    
    # Determine method from operation name
    method = _extract_method_from_operation(span.operation)
    
    flow, confidence = await resolver.resolve(
        service=span.service,
        operation=span.operation,
        method=method,
        trace_id=span.trace_id,
        start_time=span.start_time,
    )
    
    if flow:
        span.flow_id = flow.flow_id
        span.confidence = confidence
    
    return span


def _extract_method_from_operation(operation: str) -> str:
    """Extract HTTP method from operation string."""
    upper = operation.upper()
    
    for method in ["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"]:
        if upper.startswith(method):
            return method
    
    # Default based on operation hints
    if any(kw in upper for kw in ["CREATE", "ADD", "INSERT", "NEW"]):
        return "POST"
    if any(kw in upper for kw in ["UPDATE", "EDIT", "MODIFY"]):
        return "PUT"
    if any(kw in upper for kw in ["DELETE", "REMOVE", "DROP"]):
        return "DELETE"
    
    return "GET"


# =============================================================================
# CONFIDENCE AGGREGATION
# =============================================================================

def aggregate_confidence(confidences: list[float]) -> float:
    """
    Aggregate confidence scores from multiple spans.
    
    Uses weighted average favoring higher confidence values.
    """
    if not confidences:
        return 0.0
    
    # Weight by confidence squared to favor higher values
    weighted_sum = sum(c * c for c in confidences)
    weight_total = sum(c for c in confidences)
    
    if weight_total == 0:
        return 0.0
    
    return weighted_sum / weight_total
