# Implementation Plan

## Phase 0: Setup and Foundation (COMPLETE ✓)

### Completed
- [x] Repository initialized
- [x] Virtual environment created (venv/)
- [x] BRIEF.md analyzed
- [x] .env.example reviewed and .env created
- [x] Google Maps Scraper research completed (docs/PHASE0_SUMMARY.md)
- [x] docs/PLAN.md and docs/DECISIONS.md created/filled
- [x] DB models defined (apps/api/models/*.py - SQLAlchemy 1.x style with DeclarativeBase)
- [x] Alembic migrations created (migrations/versions/ initial_schema.py, add_users_and_sessions_tables.py)
- [x] Duplicate Base declarations removed from model files
- [x] Import errors fixed (scrape_jobs.py ForeignKey import, __init__.py DealStatus -> DealStage)
- [x] Model imports verified working

### Phase 0 Acceptance Criteria Met
All Phase 0 items from BRIEF.md section 20:
1. ✓ Read gosom/google-maps-scraper repo docs
2. ✓ Inspect VM requirements (ARM64)
3. ✓ Write docs/PLAN.md and docs/DECISIONS.md
4. ✓ Create repo skeleton (apps/api, apps/dashboard, scripts/, tests/)
5. ✓ .env.example exists
6. ✓ DB models match BRIEF section 5
7. ✓ Migrations exist for all models

---

## Phase 1: Scraper Adapter + Ingestion

### Goals
- Wrapper around gosom/google-maps-scraper binary
- Query generation from city/niche matrix
- CSV ingestion with normalization
- Deduplication logic
- Reject rules implementation
- Minimal dashboard (login + Leads table)

[... rest of file preserved]

## Phase 1: Scraper Adapter + Ingestion

### Goals
- Wrapper around gosom/google-maps-scraper binary
- Query generation from city/niche matrix
- CSV ingestion with normalization
- Deduplication logic
- Reject rules implementation
- Minimal dashboard (login + Leads table)

### Key Components
- `apps/scraper/adapter.py` - Go binary wrapper
- `apps/scraper/queries.py` - Query generation
- `apps/ingestion/normalize.py` - Data normalization
- `apps/ingestion/dedupe.py` - Deduplication
- `dashboard/` - FastAPI + Jinja2 frontend

## Phase 2: Enrichment and Audit

### Goals
- Website crawling for email extraction
- Owner name extraction
- Social media URL collection  
- Website audit functionality
- Scoring algorithm
- Tier classification

## Phase 3: Email Validation and Mockups

### Goals
- Email validation pipeline
- LLM gateway with fallback chain
- Mockup generator
- Visit tracking

## Phase 4: Sending Engine and Shadow Mode

### Goals
- Email composition in Italian
- QA gate implementation
- A/B variant assignment
- Sending with ramp/caps
- Unsubscribe handling

## Phase 5: Inbox Polling

### Goals
- IMAP polling for replies
- Bounce DSN detection
- Auto-reply detection
- Reply classification
- Notification system

## Phase 6: Full CRM

### Goals
- Deals Kanban board
- Projects and milestones
- Payments tracker
- Tasks and reminders
- Settings page

## Phase 7: Deployment

### Goals
- systemd service files
- Caddy configuration
- Backup scripts
- Hardening checklist

---

## Architecture Overview (from BRIEF)

### Stack
- Python 3.12
- FastAPI + Jinja2 + HTMX
- SQLite (WAL mode) + SQLAlchemy 2.x + Alembic
- APScheduler for job scheduling
- httpx + selectolax/BeautifulSoup for crawling
- Playwright (Chromium) sparingly for JS-heavy pages

### Services
- scraper-runner - invokes google-maps-scraper
- enricher - crawls sites, extracts emails/owner info
- auditor - performs website audits
- scorer/filter - calculates tier and fit_score
- validator - validates emails
- llm-gateway - manages LLM calls with fallbacks
- mockup-generator - creates demo pages
- email-composer - generates Italian emails
- sender - SMTP sending engine
- inbox-poller - IMAP polling
- reply-classifier - categorizes replies
- notifier - Telegram + email alerts
- scheduler - job scheduling
- web - dashboard
- health-monitor - system health
- backup - nightly backups

### Data Flow
```
Google Maps Scrape → Ingestion → Enrichment → Audit → Scoring → 
Queue → Compose → QA → Send → Inbox Poll → Reply Classify → 
Deal Creation → Notification
```

### Key Design Decisions (see docs/DECISIONS.md)