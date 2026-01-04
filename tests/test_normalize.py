"""
Tests for path normalization.

The most critical logic in the system.
"""

import pytest
from app.normalize.paths import (
    normalize_path,
    extract_service_from_path,
    generate_canonical_name,
    paths_are_aliases,
)


class TestNormalizePath:
    """Test URL path normalization."""
    
    def test_numeric_ids_replaced(self):
        """Numeric IDs should be replaced with {id}."""
        assert normalize_path("GET", "/orders/12345") == "GET:/orders/{id}"
        assert normalize_path("GET", "/users/1/posts/2") == "GET:/users/{id}/posts/{id}"
    
    def test_mongodb_objectids_replaced(self):
        """MongoDB ObjectIds should be replaced with {id}."""
        assert normalize_path("GET", "/users/507f1f77bcf86cd799439011") == "GET:/users/{id}"
    
    def test_uuids_replaced(self):
        """UUIDs should be replaced with {id}."""
        result = normalize_path("GET", "/items/550e8400-e29b-41d4-a716-446655440000")
        assert result == "GET:/items/{id}"
    
    def test_query_params_stripped(self):
        """Query parameters should be stripped."""
        assert normalize_path("POST", "/checkout?token=abc&ts=123") == "POST:/checkout"
    
    def test_method_preserved(self):
        """HTTP method should be preserved."""
        assert normalize_path("POST", "/orders") == "POST:/orders"
        assert normalize_path("DELETE", "/orders/123") == "DELETE:/orders/{id}"
    
    def test_case_normalized(self):
        """Path should be lowercased."""
        assert normalize_path("GET", "/Orders/123") == "GET:/orders/{id}"
    
    def test_trailing_slash_removed(self):
        """Trailing slashes should be removed."""
        assert normalize_path("GET", "/orders/") == "GET:/orders"
    
    def test_multiple_slashes_collapsed(self):
        """Multiple slashes should be collapsed."""
        assert normalize_path("GET", "/orders//123") == "GET:/orders/{id}"
    
    def test_fragment_stripped(self):
        """URL fragments should be stripped."""
        assert normalize_path("GET", "/orders/123#section") == "GET:/orders/{id}"


class TestExtractService:
    """Test service extraction from paths."""
    
    def test_basic_extraction(self):
        """Should extract first meaningful segment."""
        assert extract_service_from_path("/api/orders/123") == "orders"
        assert extract_service_from_path("/v1/payments/process") == "payments"
    
    def test_skips_version_prefix(self):
        """Should skip version prefixes."""
        assert extract_service_from_path("/v2/users") == "users"


class TestGenerateCanonicalName:
    """Test canonical name generation."""
    
    def test_get_with_id(self):
        """GET with ID should generate singular Get name."""
        assert generate_canonical_name("GET:/orders/{id}") == "GetOrder"
    
    def test_post_without_id(self):
        """POST without ID should generate Create name."""
        assert generate_canonical_name("POST:/orders") == "CreateOrders"
    
    def test_nested_paths(self):
        """Nested paths should combine parts."""
        result = generate_canonical_name("GET:/users/{id}/profile")
        assert "User" in result
        assert "Profile" in result


class TestPathsAreAliases:
    """Test alias detection."""
    
    def test_version_difference_is_alias(self):
        """Different versions should be aliases."""
        assert paths_are_aliases("POST:/checkout", "POST:/v1/checkout")
    
    def test_different_methods_not_aliases(self):
        """Different methods should not be aliases."""
        assert not paths_are_aliases("GET:/orders", "POST:/orders")
    
    def test_same_path_is_alias(self):
        """Same path should be alias of itself."""
        assert paths_are_aliases("GET:/orders/{id}", "GET:/orders/{id}")
    
    def test_singular_plural_are_aliases(self):
        """Singular and plural should be aliases."""
        assert paths_are_aliases("GET:/order/{id}", "GET:/orders/{id}")
