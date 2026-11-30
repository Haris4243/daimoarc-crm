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
- Phase 1: Scraper Adapter - In Progress
- Phase 2: Enrichment - Pending
- Phase 3: Mockups - Pending
- Phase 4: Sending Engine - Pending
- Phase 5: Inbox Polling - Pending
- Phase 6: Full CRM - Pending
- Phase 7: Deployment - Pending