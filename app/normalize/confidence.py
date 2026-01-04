"""
Confidence Scoring

Hardcoded thresholds for V1.
Tune with real data before making configurable.
"""

from app.core.constants import ConfidenceScores


def score_trace_match() -> float:
    """Confidence for direct trace_id match."""
    return ConfidenceScores.TRACE_MATCH


def score_time_overlap() -> float:
    """Confidence for time + resource correlation."""
    return ConfidenceScores.TIME_OVERLAP


def score_metric_inference() -> float:
    """Confidence for metric-only inference."""
    return ConfidenceScores.METRIC_INFER


def is_actionable(confidence: float) -> bool:
    """Check if confidence is high enough to show insights."""
    return confidence >= ConfidenceScores.MINIMUM_ACTIONABLE


def confidence_label(confidence: float) -> str:
    """Human-readable confidence label."""
    if confidence >= 0.9:
        return "high"
    if confidence >= 0.75:
        return "medium"
    if confidence >= 0.6:
        return "low"
    return "very_low"


def adjust_confidence(
    base: float,
    has_trace: bool = False,
    has_time_overlap: bool = False,
    has_service_match: bool = False,
) -> float:
    """
    Adjust confidence based on available evidence.
    
    More evidence → higher confidence.
    """
    score = base
    
    if has_trace:
        score = max(score, ConfidenceScores.TRACE_MATCH)
    
    if has_time_overlap:
        score = max(score, min(score + 0.1, ConfidenceScores.TIME_OVERLAP))
    
    if has_service_match:
        score = min(score + 0.05, 1.0)
    
    return round(score, 2)
