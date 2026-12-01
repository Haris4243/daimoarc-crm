# DaimoArc CRM System

Lead generation, cold outreach, and CRM system for Italian web agency.

## Architecture

See docs/PLAN.md and docs/ARCHITECTURE.md

## Quick Start

```bash
# Install dependencies
pip install -e ".[dev]"

# Set up environment
cp .env.example .env
# Edit .env with your settings

# Run migrations
alembic upgrade head

# Start development server
uvicorn apps.api.main:app --reload
```

## Phase Status

- Phase 0: Setup - Complete
- Phase 1: Scraper Adapter - Complete
- Phase 2: Enrichment - Complete
- Phase 3: Mockups - Pending
- Phase 4: Sending Engine - Pending
- Phase 5: Inbox Polling - Pending
- Phase 6: Full CRM - Pending
- Phase 7: Deployment - Pending

## Phase 2: Enrichment Module

Implemented enrichment service for automated company data enrichment:

- `apps/enrichment/enricher.py` - Website crawling, email extraction, social URL collection
- `apps/enrichment/website_analyzer.py` - Quality scoring and content analysis  
- `apps/enrichment/scheduler.py` - Background job scheduling with APScheduler
- `apps/api/routers/enrichment.py` - REST API endpoints (`/enrichment/companies/{id}`, `/enrichment/analyze/{url}`)