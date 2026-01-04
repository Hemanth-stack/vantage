"""
Path Normalization

This is the MOST IMPORTANT logic.
Turn noisy URLs into stable business entities.

Rules:
- Strip IDs
- Collapse query params
- Preserve intent
"""

import re
from typing import Optional


# =============================================================================
# PATH NORMALIZATION
# =============================================================================

# Patterns to replace with {id}
ID_PATTERNS = [
    # Numeric IDs: /orders/12345 → /orders/{id}
    (r"/\d+", "/{id}"),
    
    # MongoDB ObjectIds: /users/507f1f77bcf86cd799439011
    (r"/[a-f0-9]{24}", "/{id}"),
    
    # UUIDs: /items/550e8400-e29b-41d4-a716-446655440000
    (r"/[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}", "/{id}"),
    
    # Short UUIDs / Base64: /orders/abc123XYZ
    (r"/[A-Za-z0-9_-]{20,}", "/{id}"),
    
    # Hex strings: /tx/0x1234abcd
    (r"/0x[a-f0-9]+", "/{id}"),
]

# Query params to always strip
STRIP_PARAMS = [
    "token",
    "api_key",
    "apikey",
    "key",
    "timestamp",
    "ts",
    "nonce",
    "signature",
    "sig",
]


def normalize_path(method: str, raw_path: str) -> str:
    """
    Normalize a URL path into a stable canonical form.
    
    Examples:
        GET:/orders/12345 → GET:/orders/{id}
        POST:/checkout?token=abc → POST:/checkout
        GET:/users/507f1f77bcf86cd799439011/profile → GET:/users/{id}/profile
    
    Args:
        method: HTTP method (GET, POST, etc.)
        raw_path: Raw URL path including query string
    
    Returns:
        Normalized path in format "METHOD:/path"
    """
    method = method.upper()
    path = raw_path.lower()
    
    # Strip query string
    path = path.split("?")[0]
    
    # Strip fragment
    path = path.split("#")[0]
    
    # Apply ID replacement patterns
    for pattern, replacement in ID_PATTERNS:
        path = re.sub(pattern, replacement, path, flags=re.IGNORECASE)
    
    # Collapse multiple slashes
    path = re.sub(r"/+", "/", path)
    
    # Remove trailing slash (except for root)
    if path != "/" and path.endswith("/"):
        path = path.rstrip("/")
    
    # Ensure leading slash
    if not path.startswith("/"):
        path = "/" + path
    
    return f"{method}:{path}"


def extract_service_from_path(path: str) -> Optional[str]:
    """
    Attempt to extract service hint from path.
    
    Examples:
        /api/orders/123 → orders
        /v1/payments/process → payments
    """
    # Remove common prefixes
    clean = re.sub(r"^/(api|v\d+)/", "/", path.lower())
    
    # Get first meaningful segment
    parts = [p for p in clean.split("/") if p and p != "{id}"]
    
    if parts:
        return parts[0]
    
    return None


def generate_canonical_name(normalized_path: str) -> str:
    """
    Generate a human-readable canonical name from normalized path.
    
    Examples:
        GET:/orders/{id} → GetOrder
        POST:/checkout → CreateCheckout
        GET:/users/{id}/profile → GetUserProfile
    """
    method, path = normalized_path.split(":", 1)
    
    # Method to action mapping
    action_map = {
        "GET": "Get",
        "POST": "Create",
        "PUT": "Update",
        "PATCH": "Patch",
        "DELETE": "Delete",
    }
    
    action = action_map.get(method, method.title())
    
    # Extract meaningful path parts
    parts = [
        p.replace("{id}", "").title()
        for p in path.split("/")
        if p and p != "{id}"
    ]
    
    if not parts:
        return f"{action}Root"
    
    # Handle singular/plural for {id} patterns
    name_parts = []
    path_segments = path.split("/")
    
    for i, segment in enumerate(path_segments):
        if not segment:
            continue
        if segment == "{id}":
            continue
        
        # Check if next segment is {id} - use singular form
        next_is_id = (i + 1 < len(path_segments) and 
                      path_segments[i + 1] == "{id}")
        
        name = segment.title()
        
        # Simple singularization for common cases
        if next_is_id and name.endswith("s") and len(name) > 3:
            name = name[:-1]  # orders → Order
        
        name_parts.append(name)
    
    return action + "".join(name_parts)


# =============================================================================
# FLOW MATCHING
# =============================================================================

def paths_are_aliases(path1: str, path2: str) -> bool:
    """
    Check if two normalized paths are likely aliases of same flow.
    
    Examples:
        POST:/checkout and POST:/v1/checkout → True
        GET:/orders/{id} and GET:/order/{id} → True
    """
    # Strip version prefixes
    p1 = re.sub(r"^(GET|POST|PUT|PATCH|DELETE):/(v\d+/)?", "", path1)
    p2 = re.sub(r"^(GET|POST|PUT|PATCH|DELETE):/(v\d+/)?", "", path2)
    
    # Must have same method
    m1 = path1.split(":")[0]
    m2 = path2.split(":")[0]
    
    if m1 != m2:
        return False
    
    # Check structural similarity
    parts1 = [p for p in p1.split("/") if p]
    parts2 = [p for p in p2.split("/") if p]
    
    if len(parts1) != len(parts2):
        return False
    
    matches = 0
    for a, b in zip(parts1, parts2):
        if a == b:
            matches += 1
        elif a == "{id}" or b == "{id}":
            matches += 1
        elif _singular_match(a, b):
            matches += 0.8
    
    return (matches / len(parts1)) >= 0.8


def _singular_match(a: str, b: str) -> bool:
    """Check if strings are singular/plural variants."""
    if a.rstrip("s") == b.rstrip("s"):
        return True
    return False
