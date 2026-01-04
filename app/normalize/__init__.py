"""Normalize module exports."""

from app.normalize.paths import (
    normalize_path,
    extract_service_from_path,
    generate_canonical_name,
    paths_are_aliases,
)
from app.normalize.flows import (
    FlowResolver,
    attach_flow_to_span,
    aggregate_confidence,
)
from app.normalize.confidence import (
    score_trace_match,
    score_time_overlap,
    score_metric_inference,
    is_actionable,
    confidence_label,
    adjust_confidence,
)

__all__ = [
    # Paths
    "normalize_path",
    "extract_service_from_path",
    "generate_canonical_name",
    "paths_are_aliases",
    # Flows
    "FlowResolver",
    "attach_flow_to_span",
    "aggregate_confidence",
    # Confidence
    "score_trace_match",
    "score_time_overlap",
    "score_metric_inference",
    "is_actionable",
    "confidence_label",
    "adjust_confidence",
]
