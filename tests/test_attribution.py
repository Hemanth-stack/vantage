"""
Tests for cost attribution.
"""

import pytest
from app.attribution.cost import PricingModel


class TestPricingModel:
    """Test cost estimation logic."""
    
    def test_zero_usage_zero_cost(self):
        """Zero usage should result in zero cost."""
        cost = PricingModel.estimate(0, 0, 0)
        assert cost == 0.0
    
    def test_cpu_contributes_to_cost(self):
        """CPU usage should contribute to cost."""
        cost_with_cpu = PricingModel.estimate(1000, 0, 0)
        cost_without_cpu = PricingModel.estimate(0, 0, 0)
        assert cost_with_cpu > cost_without_cpu
    
    def test_memory_contributes_to_cost(self):
        """Memory usage should contribute to cost."""
        cost_with_mem = PricingModel.estimate(0, 1000, 0)
        cost_without_mem = PricingModel.estimate(0, 0, 0)
        assert cost_with_mem > cost_without_mem
    
    def test_network_contributes_to_cost(self):
        """Network usage should contribute to cost."""
        cost_with_net = PricingModel.estimate(0, 0, 1000000)
        cost_without_net = PricingModel.estimate(0, 0, 0)
        assert cost_with_net > cost_without_net
    
    def test_combined_resources(self):
        """Combined resources should add up."""
        cpu_only = PricingModel.estimate(1000, 0, 0)
        mem_only = PricingModel.estimate(0, 1000, 0)
        combined = PricingModel.estimate(1000, 1000, 0)
        
        # Combined should be roughly sum (allowing for floating point)
        assert abs(combined - (cpu_only + mem_only)) < 0.0001
    
    def test_scaling_is_linear(self):
        """Doubling usage should roughly double cost."""
        cost_1x = PricingModel.estimate(1000, 1000, 1000000)
        cost_2x = PricingModel.estimate(2000, 2000, 2000000)
        
        # Allow for small floating point differences
        assert abs(cost_2x - (cost_1x * 2)) < 0.0001
