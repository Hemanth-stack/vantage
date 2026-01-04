# Vantage 🚀

**Cost Intelligence Platform** — Know what your code actually costs.

> Turn observability + cloud spend into actionable, per-endpoint cost visibility.

## Overview

Vantage is a multi-tenant SaaS platform that:

1. **Ingests** data from Datadog, AWS, and GitHub
2. **Normalizes** noisy URLs into stable business flows
3. **Attributes** infrastructure costs to execution paths
4. **Correlates** incidents with code changes

**The core insight:** Every API call has a real infrastructure cost. Vantage tells you what that cost is.

## Quick Start

```bash
# Clone and setup
cd /opt/hemanth/vantage
cp .env.example .env

# Start services
docker-compose up -d

# API is available at http://localhost:8000
# Docs at http://localhost:8000/docs
```

## Architecture

```
[Vendor APIs]
     ↓
[Ingest Adapters]   ← thin, dumb
     ↓
[Normalization Engine] ← thick, smart (THE MOAT)
     ↓
[Core Entities]
     ↓
[Attribution Engine]
```

### Core Entities

| Entity | Purpose | Retention |
|--------|---------|-----------|
| ExecutionSpan | Raw trace data | 48 hours |
| ExecutionFlow | Normalized business flow | Forever |
| ExecutionPathBundle | Aggregated metrics | 90 days |
| CostAttribution | Cost per flow | 1 year |
| IncidentWindow | Detected anomalies | Forever |
| ChangeSuspect | Correlated changes | Forever |

## API Endpoints

### Tenants
- `POST /api/v1/tenants` - Create tenant
- `GET /api/v1/tenants` - List tenants
- `GET /api/v1/tenants/{id}` - Get tenant

### Flows
- `GET /api/v1/flows?tenant_id={id}` - List flows with metrics
- `GET /api/v1/flows/{id}?tenant_id={id}` - Flow details
- `GET /api/v1/flows/top-cost?tenant_id={id}` - Top cost flows

### Costs
- `GET /api/v1/costs/summary?tenant_id={id}` - Cost summary
- `GET /api/v1/costs/trends?tenant_id={id}` - Cost over time
- `GET /api/v1/costs/by-service?tenant_id={id}` - Cost by service

### Incidents
- `GET /api/v1/incidents?tenant_id={id}` - List incidents
- `GET /api/v1/incidents/{id}?tenant_id={id}` - Incident with suspects
- `POST /api/v1/incidents/{id}/resolve` - Resolve incident

### Webhooks
- `POST /api/v1/webhooks/github/{tenant_id}` - GitHub webhook

### Health
- `GET /health` - Health check
- `GET /ready` - Readiness check

## Configuration

All configuration via environment variables:

```bash
# Integrations
DATADOG_API_KEY=xxx
DATADOG_APP_KEY=xxx
AWS_ACCESS_KEY_ID=xxx
AWS_SECRET_ACCESS_KEY=xxx
GITHUB_WEBHOOK_SECRET=xxx

# Retention
RAW_SPAN_RETENTION_HOURS=48
BUNDLE_RETENTION_DAYS=90
```

See `.env.example` for full configuration.

## Development

```bash
# Install dependencies
pip install -r requirements.txt

# Run locally
uvicorn app.main:app --reload

# Run tests
pytest

# Format code
black app/
ruff check app/
```

## Project Structure

```
app/
├── api/routes/      # REST endpoints
├── attribution/     # Cost attribution engine
├── core/           # Schemas, config, constants
├── infra/          # Postgres, Redis
├── ingest/         # Vendor adapters (Datadog, AWS, GitHub)
├── jobs/           # Background workers
├── models/         # Database models
├── normalize/      # Path normalization, flow resolution
└── main.py         # Application entry point
```

## Key Design Decisions

### 1. Normalize Into Your Model
Vendor data is input. Your entities are output. Never expose raw Datadog/AWS objects downstream.

### 2. Confidence Scoring
We NEVER drop data. We downgrade confidence. This allows insights even with imperfect tracing.

### 3. Tenant Isolation
Every entity has `tenant_id` as first column. Row-level isolation from day 1.

### 4. Aggregation Over Storage
Raw spans retained 48 hours max. We sell answers, not telemetry.

### 5. Stale But Honest
Never say "broken". Say "stale with context". Show freshness status per source.

## Success Criteria

```
AWS metrics only  → cost per endpoint works
Datadog only     → behavior works
GitHub only      → change timeline works
Any two combined → insight emerges
All three        → magic
```

**If any component becomes mandatory → we failed.**

## License

Proprietary - All rights reserved
# vantage
