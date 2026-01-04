# 📚 Vantage API Reference

> Complete API documentation for the Vantage Cost Intelligence Platform
> **Version**: 0.1.0 | **Base URL**: `/api/v1`

---

## 🏗️ Modules Overview

| Module | Purpose | Endpoints | Status |
|--------|---------|-----------|--------|
| **Tenants** | Multi-tenant management | 4 | ✅ Complete |
| **Flows** | Execution flow queries | 3 | ✅ Complete |
| **Costs** | Cost analysis & breakdown | 3 | ✅ Complete |
| **Incidents** | Incident detection & correlation | 3 | ✅ Complete |
| **Webhooks** | External integrations | 2 | ✅ Complete |
| **Health** | System health checks | 3 | ✅ Complete |

**Total Endpoints**: 18

---

## 🔐 Authentication

All tenant-scoped endpoints require a valid `tenant_id` parameter. API key authentication is planned for production.

```bash
# Example: List flows for a tenant
curl "http://localhost:8000/api/v1/flows?tenant_id={uuid}"
```

---

# 📦 Module: Tenants

**Purpose**: Manage multi-tenant accounts with API key provisioning.

**File**: `app/api/routes/tenants.py`

## Endpoints

### `POST /api/v1/tenants`
**Create a new tenant with API key**

Creates a new tenant account and generates an API key (shown only once).

**Request Body**:
```json
{
  "name": "Acme Corp",
  "slug": "acme",
  "environment": "prod",
  "region": "us-east-1",
  "cloud_provider": "aws"
}
```

**Response** `201 Created`:
```json
{
  "id": "550e8400-e29b-41d4-a716-446655440000",
  "name": "Acme Corp",
  "slug": "acme",
  "environment": "prod",
  "region": "us-east-1",
  "cloud_provider": "aws",
  "is_active": true,
  "api_key": "vnt_abc123..."  // Only shown on creation
}
```

**Errors**:
- `409 Conflict`: Slug already exists

---

### `GET /api/v1/tenants`
**List all tenants**

Returns all registered tenants ordered by creation date.

**Response** `200 OK`:
```json
[
  {
    "id": "550e8400-e29b-41d4-a716-446655440000",
    "name": "Acme Corp",
    "slug": "acme",
    "environment": "prod",
    "region": "us-east-1",
    "cloud_provider": "aws",
    "is_active": true
  }
]
```

---

### `GET /api/v1/tenants/{tenant_id}`
**Get tenant by ID**

Retrieves a specific tenant's details.

**Path Parameters**:
- `tenant_id` (UUID): Tenant identifier

**Response** `200 OK`:
```json
{
  "id": "550e8400-e29b-41d4-a716-446655440000",
  "name": "Acme Corp",
  "slug": "acme",
  "environment": "prod",
  "region": "us-east-1",
  "cloud_provider": "aws",
  "is_active": true
}
```

**Errors**:
- `404 Not Found`: Tenant not found

---

### `DELETE /api/v1/tenants/{tenant_id}`
**Delete tenant (soft delete)**

Deactivates a tenant (sets `is_active` to false). Data is retained.

**Path Parameters**:
- `tenant_id` (UUID): Tenant identifier

**Response** `204 No Content`

**Errors**:
- `404 Not Found`: Tenant not found

---

# 📦 Module: Flows

**Purpose**: Query and analyze execution flows (normalized API endpoints).

**File**: `app/api/routes/flows.py`

## Core Concepts

- **ExecutionFlow**: A normalized business operation (e.g., `POST:/orders/{id}`)
- **Canonical Name**: Human-readable name (e.g., `CreateOrder`)
- **Confidence**: How certain we are about the flow mapping (0.0-1.0)

## Endpoints

### `GET /api/v1/flows`
**List all flows with aggregated metrics**

Returns flows for a tenant with cost, latency, and error metrics.

**Query Parameters**:
- `tenant_id` (UUID, required): Tenant identifier
- `hours` (int, default=24): Lookback window (1-168 hours)

**Response** `200 OK`:
```json
[
  {
    "flow_id": "550e8400-e29b-41d4-a716-446655440000",
    "canonical_name": "CreateOrder",
    "normalized_path": "POST:/orders/{id}",
    "total_requests": 15420,
    "error_rate": 2.3,
    "p95_latency_ms": 245.5,
    "estimated_cost": 12.45,
    "confidence": 0.92,
    "confidence_label": "high"
  }
]
```

**Sorting**: By estimated cost (descending)

---

### `GET /api/v1/flows/{flow_id}`
**Get flow details with recent bundles**

Returns detailed flow information including recent 5-minute execution bundles.

**Path Parameters**:
- `flow_id` (UUID): Flow identifier

**Query Parameters**:
- `tenant_id` (UUID, required): Tenant identifier
- `hours` (int, default=24): Lookback window

**Response** `200 OK`:
```json
{
  "flow_id": "550e8400-e29b-41d4-a716-446655440000",
  "tenant_id": "...",
  "canonical_name": "CreateOrder",
  "normalized_path": "POST:/orders/{id}",
  "aliases": [
    "POST:/orders/{id}",
    "POST:/v1/orders/{id}"
  ],
  "confidence": 0.92,
  "confidence_label": "high",
  "total_requests": 15420,
  "first_seen": "2026-01-01T00:00:00Z",
  "last_seen": "2026-01-04T12:00:00Z",
  "recent_bundles": [
    {
      "bundle_id": "...",
      "time_window_start": "2026-01-04T11:55:00Z",
      "time_window_end": "2026-01-04T12:00:00Z",
      "total_requests": 142,
      "error_count": 3,
      "error_rate": 2.1,
      "p50_latency_ms": 120.5,
      "p95_latency_ms": 245.5,
      "p99_latency_ms": 450.2,
      "estimated_cost": 0.0523,
      "confidence": 0.91,
      "top_contributors": ["orders-service", "payments-db"]
    }
  ]
}
```

**Errors**:
- `404 Not Found`: Flow not found

---

### `GET /api/v1/flows/top-cost`
**Get top cost flows**

Returns flows sorted by cost (highest first).

**Query Parameters**:
- `tenant_id` (UUID, required): Tenant identifier
- `hours` (int, default=24): Lookback window
- `limit` (int, default=10): Max results (1-50)

**Response** `200 OK`:
```json
[
  {
    "flow_id": "...",
    "canonical_name": "CreateOrder",
    "normalized_path": "POST:/orders/{id}",
    "total_requests": 15420,
    "error_rate": 2.3,
    "p95_latency_ms": 245.5,
    "estimated_cost": 12.45,
    "confidence": 0.92,
    "confidence_label": "high"
  }
]
```

---

# 📦 Module: Costs

**Purpose**: Cost analysis, breakdown by flow/service, and trend tracking.

**File**: `app/api/routes/costs.py`

## Core Concepts

- **Cost Attribution**: Infrastructure cost mapped to execution flows
- **Cost per Request**: Estimated cost for a single API call
- **Contributors**: Services that drove the cost

## Endpoints

### `GET /api/v1/costs/summary`
**Get cost summary for a tenant**

Returns total cost breakdown with top spending flows.

**Query Parameters**:
- `tenant_id` (UUID, required): Tenant identifier
- `hours` (int, default=24): Lookback window

**Response** `200 OK`:
```json
{
  "tenant_id": "550e8400-e29b-41d4-a716-446655440000",
  "time_window_start": "2026-01-03T12:00:00Z",
  "time_window_end": "2026-01-04T12:00:00Z",
  "total_cost": 184.32,
  "total_requests": 1245000,
  "cost_per_request": 0.000148,
  "top_flows": [
    {
      "flow_id": "...",
      "canonical_name": "CreateOrder",
      "normalized_path": "POST:/orders/{id}",
      "estimated_cost": 45.23,
      "percentage": 24.5,
      "total_requests": 15420,
      "cost_per_request": 0.00293,
      "confidence": 0.92,
      "confidence_label": "high"
    }
  ]
}
```

---

### `GET /api/v1/costs/trends`
**Get cost trends over time**

Returns hourly cost buckets for trend visualization.

**Query Parameters**:
- `tenant_id` (UUID, required): Tenant identifier
- `hours` (int, default=24): Lookback window

**Response** `200 OK`:
```json
[
  {
    "timestamp": "2026-01-04T10:00:00Z",
    "estimated_cost": 7.65,
    "total_requests": 52340
  },
  {
    "timestamp": "2026-01-04T11:00:00Z",
    "estimated_cost": 8.12,
    "total_requests": 55120
  }
]
```

---

### `GET /api/v1/costs/by-service`
**Get cost breakdown by service**

Returns cost attributed to each service.

**Query Parameters**:
- `tenant_id` (UUID, required): Tenant identifier
- `hours` (int, default=24): Lookback window

**Response** `200 OK`:
```json
[
  {
    "service": "orders-service",
    "estimated_cost": 45.23,
    "percentage": 24.5
  },
  {
    "service": "payments-db",
    "estimated_cost": 32.10,
    "percentage": 17.4
  }
]
```

---

# 📦 Module: Incidents

**Purpose**: Detect anomalies, correlate with changes, and track resolution.

**File**: `app/api/routes/incidents.py`

## Core Concepts

- **Incident Window**: Detected anomaly time period
- **Spike Detection**: 2.5x baseline = incident
- **Suspects**: Potential causing changes (NOT verdicts)

## Endpoints

### `GET /api/v1/incidents`
**List incidents for a tenant**

Returns detected incidents with optional filtering.

**Query Parameters**:
- `tenant_id` (UUID, required): Tenant identifier
- `hours` (int, default=24): Lookback window
- `resolved` (bool, optional): Filter by resolution status

**Response** `200 OK`:
```json
[
  {
    "incident_id": "550e8400-e29b-41d4-a716-446655440000",
    "tenant_id": "...",
    "start_time": "2026-01-04T10:15:00Z",
    "end_time": null,
    "duration_minutes": null,
    "affected_services": ["orders-service", "payments-db"],
    "affected_flows": ["..."],
    "error_rate_spike": 15.2,
    "latency_spike_ms": 1250.5,
    "baseline_error_rate": 2.1,
    "baseline_latency_ms": 245.0,
    "estimated_cost_impact": 12.50,
    "is_resolved": false,
    "created_at": "2026-01-04T10:16:00Z"
  }
]
```

---

### `GET /api/v1/incidents/{incident_id}`
**Get incident details with suspects**

Returns incident with correlated change suspects.

**Path Parameters**:
- `incident_id` (UUID): Incident identifier

**Query Parameters**:
- `tenant_id` (UUID, required): Tenant identifier

**Response** `200 OK`:
```json
{
  "incident_id": "550e8400-e29b-41d4-a716-446655440000",
  "tenant_id": "...",
  "start_time": "2026-01-04T10:15:00Z",
  "end_time": null,
  "duration_minutes": null,
  "affected_services": ["orders-service"],
  "affected_flows": ["..."],
  "error_rate_spike": 15.2,
  "baseline_error_rate": 2.1,
  "latency_spike_ms": null,
  "baseline_latency_ms": null,
  "estimated_cost_impact": 12.50,
  "is_resolved": false,
  "created_at": "2026-01-04T10:16:00Z",
  "suspects": [
    {
      "suspect_id": "...",
      "change_event_id": "...",
      "rank": 1,
      "score": 0.85,
      "reasons": [
        "time_proximity:very_close",
        "service_overlap:orders-service",
        "file_path_match:config"
      ],
      "repository": "acme/orders-service",
      "commit_sha": "abc123",
      "commit_message": "Update payment config",
      "author": "jdoe",
      "timestamp": "2026-01-04T10:12:00Z"
    }
  ]
}
```

**Errors**:
- `404 Not Found`: Incident not found

---

### `POST /api/v1/incidents/{incident_id}/resolve`
**Mark incident as resolved**

Closes an incident and calculates duration.

**Path Parameters**:
- `incident_id` (UUID): Incident identifier

**Query Parameters**:
- `tenant_id` (UUID, required): Tenant identifier

**Response** `200 OK`:
```json
{
  "incident_id": "...",
  "is_resolved": true,
  "end_time": "2026-01-04T10:45:00Z",
  "duration_minutes": 30.0,
  ...
}
```

**Errors**:
- `404 Not Found`: Incident not found

---

# 📦 Module: Webhooks

**Purpose**: Receive external events (GitHub) and track data freshness.

**File**: `app/api/routes/webhooks.py`

## Endpoints

### `POST /api/v1/webhooks/github/{tenant_id}`
**Receive GitHub webhook events**

Processes push and deployment events for change tracking.

**Path Parameters**:
- `tenant_id` (UUID): Tenant identifier

**Headers**:
- `X-GitHub-Event`: Event type (push, deployment, deployment_status)
- `X-Hub-Signature-256`: HMAC signature (optional, required if secret configured)

**Request Body**: GitHub webhook payload (varies by event)

**Response** `200 OK`:
```json
{
  "status": "processed",
  "message": "Processed push event",
  "event_id": "550e8400-e29b-41d4-a716-446655440000"
}
```

**Possible Statuses**:
- `processed`: Event was saved
- `ignored`: Event type not relevant (e.g., star, fork)

**Errors**:
- `401 Unauthorized`: Invalid signature
- `404 Not Found`: Tenant not found

---

### `GET /api/v1/freshness/{tenant_id}`
**Get data freshness for all sources**

Returns health status of each integration. We never say "broken" — we say "stale with context."

**Path Parameters**:
- `tenant_id` (UUID): Tenant identifier

**Response** `200 OK`:
```json
[
  {
    "source": "datadog",
    "status": "healthy",
    "last_sync": "2026-01-04T12:00:00Z",
    "reason": null
  },
  {
    "source": "aws_cloudwatch",
    "status": "degraded",
    "last_sync": "2026-01-04T11:45:00Z",
    "reason": "rate_limited"
  },
  {
    "source": "github",
    "status": "healthy",
    "last_sync": "2026-01-04T11:58:00Z",
    "reason": null
  }
]
```

**Freshness Statuses**:
| Status | Meaning | Threshold |
|--------|---------|-----------|
| `healthy` | Data is current | < 10 minutes |
| `degraded` | Data is delayed | 10-30 minutes |
| `stale` | Data is old | > 30 minutes |

---

# 📦 Module: Health

**Purpose**: System health and readiness checks.

**File**: `app/main.py`

## Endpoints

### `GET /health`
**Health check**

Basic liveness probe.

**Response** `200 OK`:
```json
{
  "status": "healthy"
}
```

---

### `GET /ready`
**Readiness check**

Indicates if the service is ready to accept traffic.

**Response** `200 OK`:
```json
{
  "status": "ready"
}
```

---

### `GET /`
**Root endpoint**

API information and documentation link.

**Response** `200 OK`:
```json
{
  "name": "Vantage",
  "version": "0.1.0",
  "description": "Cost Intelligence Platform",
  "docs": "/docs"
}
```

---

# 🔧 Background Jobs

These are not API endpoints but scheduled workers that run automatically.

| Job | Schedule | Purpose |
|-----|----------|---------|
| **Ingestion Worker** | Every 5 minutes | Fetch data from Datadog, AWS |
| **Compaction Job** | Every 6 hours | Aggregate spans → bundles, cleanup |
| **Incident Detection** | Continuous | Detect spikes, correlate changes |

---

# 📊 Data Flow Summary

```
┌─────────────────────────────────────────────────────────────────┐
│                        EXTERNAL SOURCES                         │
├─────────────────┬─────────────────┬─────────────────────────────┤
│    Datadog      │      AWS        │         GitHub              │
│   (traces)      │  (CloudWatch)   │       (webhooks)            │
└────────┬────────┴────────┬────────┴────────────┬────────────────┘
         │                 │                      │
         ▼                 ▼                      ▼
┌─────────────────────────────────────────────────────────────────┐
│                      INGEST ADAPTERS                            │
│  • Thin layer: fetch, lightly map, timestamp                    │
│  • Rate limiting per tenant                                     │
│  • Freshness tracking                                           │
└─────────────────────────────┬───────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                   NORMALIZATION ENGINE (MOAT)                   │
│  • Path normalization: /orders/123 → /orders/{id}               │
│  • Flow resolution with confidence scoring                      │
│  • Alias detection and storage                                  │
└─────────────────────────────┬───────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                      CORE ENTITIES                              │
├─────────────────┬─────────────────┬─────────────────────────────┤
│ ExecutionSpan   │ ExecutionFlow   │ ExecutionPathBundle         │
│ (48h retention) │ (permanent)     │ (90 day retention)          │
└────────┬────────┴────────┬────────┴────────────┬────────────────┘
         │                 │                      │
         ▼                 ▼                      ▼
┌─────────────────────────────────────────────────────────────────┐
│                    ATTRIBUTION ENGINE                           │
│  • Cost per flow calculation                                    │
│  • Incident detection (2.5x spike)                              │
│  • Change correlation (blame engine)                            │
└─────────────────────────────┬───────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                         REST API                                │
│  /tenants  /flows  /costs  /incidents  /webhooks                │
└─────────────────────────────────────────────────────────────────┘
```

---

# 🧪 Testing the API

### Quick Start
```bash
# Start services
docker-compose up -d

# Create a tenant
curl -X POST http://localhost:8000/api/v1/tenants \
  -H "Content-Type: application/json" \
  -d '{"name": "Test Corp", "slug": "test"}'

# Save the tenant_id from response, then:
export TENANT_ID="<uuid-from-response>"

# Get cost summary
curl "http://localhost:8000/api/v1/costs/summary?tenant_id=$TENANT_ID"

# Check data freshness
curl "http://localhost:8000/api/v1/freshness/$TENANT_ID"

# Interactive docs
open http://localhost:8000/docs
```

---

# 📝 Error Responses

All errors follow this format:

```json
{
  "detail": "Human-readable error message"
}
```

| Status Code | Meaning |
|-------------|---------|
| `400` | Bad Request - Invalid input |
| `401` | Unauthorized - Invalid signature/auth |
| `404` | Not Found - Resource doesn't exist |
| `409` | Conflict - Duplicate resource |
| `422` | Validation Error - Invalid parameters |
| `500` | Internal Error - Server issue |

---

*Generated: 2026-01-04 | Vantage v0.1.0*
