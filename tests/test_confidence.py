"""
Tests for confidence scoring.
"""

import pytest
from app.normalize.confidence import (
    score_trace_match,
    score_time_overlap,
    score_metric_inference,
    is_actionable,
    confidence_label,
    adjust_confidence,
)
from app.core.constants import ConfidenceScores


class TestConfidenceScores:
    """Test confidence score functions."""
    
    def test_trace_match_score(self):
        """Trace match should return highest confidence."""
        assert score_trace_match() == ConfidenceScores.TRACE_MATCH
        assert score_trace_match() == 0.95
    
    def test_time_overlap_score(self):
        """Time overlap should return medium confidence."""
        assert score_time_overlap() == ConfidenceScores.TIME_OVERLAP
        assert score_time_overlap() == 0.75
    
    def test_metric_inference_score(self):
        """Metric inference should return lowest confidence."""
        assert score_metric_inference() == ConfidenceScores.METRIC_INFER
        assert score_metric_inference() == 0.60


class TestIsActionable:
    """Test actionability threshold."""
    
    def test_high_confidence_actionable(self):
        """High confidence should be actionable."""
        assert is_actionable(0.95) is True
        assert is_actionable(0.75) is True
    
    def test_low_confidence_not_actionable(self):
        """Low confidence should not be actionable."""
        assert is_actionable(0.5) is False
        assert is_actionable(0.3) is False
    
    def test_boundary_confidence(self):
        """Test boundary case."""
        assert is_actionable(0.65) is True
        assert is_actionable(0.64) is False


class TestConfidenceLabel:
    """Test human-readable labels."""
    
    def test_high_label(self):
        """High confidence should return 'high'."""
        assert confidence_label(0.95) == "high"
        assert confidence_label(0.90) == "high"
    
    def test_medium_label(self):
        """Medium confidence should return 'medium'."""
        assert confidence_label(0.80) == "medium"
        assert confidence_label(0.75) == "medium"
    
    def test_low_label(self):
        """Low confidence should return 'low'."""
        assert confidence_label(0.65) == "low"
        assert confidence_label(0.60) == "low"
    
    def test_very_low_label(self):
        """Very low confidence should return 'very_low'."""
        assert confidence_label(0.5) == "very_low"
        assert confidence_label(0.3) == "very_low"


class TestAdjustConfidence:
    """Test confidence adjustment based on evidence."""
    
    def test_trace_boosts_confidence(self):
        """Having trace should boost confidence."""
        result = adjust_confidence(0.6, has_trace=True)
        assert result == 0.95
    
    def test_time_overlap_boosts(self):
        """Time overlap should boost slightly."""
        result = adjust_confidence(0.6, has_time_overlap=True)
        assert result > 0.6
    
    def test_service_match_boosts(self):
        """Service match should boost slightly."""
        result = adjust_confidence(0.6, has_service_match=True)
        assert result > 0.6
    
    def test_combined_evidence(self):
        """Combined evidence should compound."""
        result = adjust_confidence(
            0.6,
            has_time_overlap=True,
            has_service_match=True,
        )
        assert result > 0.7
    
    def test_never_exceeds_one(self):
        """Confidence should never exceed 1.0."""
        result = adjust_confidence(
            0.95,
            has_trace=True,
            has_time_overlap=True,
            has_service_match=True,
        )
        assert result <= 1.0
