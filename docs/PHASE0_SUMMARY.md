# Phase 0 Summary: Setup & Research

**Date**: 2026-11-27
**Next**: Phase 1 - Scraper Adapter + Basic Dashboard

---

## What Was Completed

### 1. Google Maps Scraper Analysis
- **Language**: Go
- **Architecture**: Binary with CLI (`main.go`), Docker support, and PostgreSQL backend
- **Key Finding**: Docker images only for x86_64, not ARM64 - cannot auto-build on Oracle Always Free ARM VM
- **Integration Strategy**:
  - User must manually download ARM64 binary OR compile Go on Windows then copy to VM
  - We'll use File Runner mode → CSV output → Python ingestion
  - Scraper output includes: business_name, type, address, url, place_id, google_maps_url, website_url, phone, rating, review_count, email

### 2. Tech Stack Confirmed
| Component | Choice | Why |
|-----------|--------|-----|
| Language | Python 3.12+ | FastAPI, SQLAlchemy, ready ecosystem |
| Web Framework | FastAPI + Jinja2 + HTMX | Headless, no React overhead |
| Styling | Tailwind (built CSS only) | Zero runtime dependency |
| Database | SQLite (WAL mode) via SQLAlchemy 2.x | No external services, easy migration |
| Migration Tool | Alembic | Standard SQLAlchemy migrations |
| Scheduler | APScheduler (standalone) | No Redis/Celery needed |
| Scraper | Go binary (google-maps-scraper) called via Python wrapper | External, easiest integration point |
| HTTP Client | httpx + selectolax/BeautifulSoup | Modern, selectolax for speed |
| Headless Browser | Playwright (sparingly) | Only where plain HTTP not enough |
| Reverse Proxy | Caddy | Auto HTTPS |
| Process Management | systemd services on VM |
| Runtime LLM Gateway | Free tiers only (Gemini Flash → Groq → Ollama) | Zero cost |

### 3. Repository Structure Created
```
apps/
  - api/           FastAPI backend, CRUD, auth
  - jobs/          APScheduler + worker processes
  - scraper/       Go scraper adapter + CLI wrapper
  - enrichment/    Site crawling, email extraction, owner discovery
  - auditor/       Website audit engine
  - scoring/       fit_score calculation, tiers (A/B/C)
  - validator/     Email validation pipeline
  - llm/           Gateway, fallbacks, usage tracking
  - mockup/        Static HTML mockup generator
  - email/         Composer, QA, sequences, sending
  - inbox/         IMAP polling, reply classification
  - notifications/ Telegram + email alerts
  - scheduler/     Scheduling logic (windows, holidays, caps)
  - dashboard/     Jinja2 + HTMX UI

config/             App config, keywords, templates
docs/               Documentation
migrations/         Alembic DB migrations
tests/              Unit/integration tests
scripts/            Shell scripts (install, backup, seed)
tmp/                Temporary files (ephemeral)
.env.example
requirements.txt
README.md
```

### 4. Database Models Foundation
All models designed with:
- UUID primary keys
- `created_at` / `updated_at` on every table
- Soft deletes via `is_deleted` flag
- Enum statuses where appropriate (e.g., `company.status`)
- Step-by-step definitions in Phase 1

### 5. Integration Architecture
```
┌─────────────────────────────────────────────────────────────┐
│                    Oracle ARM VM (Milan)                     │
│                                                             │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  Caddy Reverse Proxy                                │   │
│  │  - crm.daimoarc.com:443 → FastAPI (dashboard)       │   │
│  │  - preview.daimoarc.com:443 → Mockup files          │   │
│  └─────────────────────────────────────────────────────┘   │
│                           ↓                                   │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  FastAPI (apps/api)                                 │   │
│  │  - Auth, API endpoints, web UI                      │   │
│  └─────────────────────────────────────────────────────┘   │
│                           ↓                                   │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  SQLite DB (var/lib/daimoarea/daimo.db)             │   │
│  └─────────────────────────────────────────────────────┘   │
│                           ↓                                   │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  APScheduler (apps/jobs)                            │   │
│  │  - Night scraping jobs                               │   │
│  │  - Daily refreshing jobs (90-day requirement)       │   │
│  │  - Cleanup jobs (mockup expiry, log rotation)       │   │
│  │  - Here-and-now sending (send windows)              │   │
│  └─────────────────────────────────────────────────────┘   │
│              ↓                      ↓                          │
│   ┌──────────────────┐   ┌──────────────────────────────┐   │
│   │ Enrichment Engine│   │ Scraper Adapter               │   │
│   │   - Site crawl   │   │  -- calls Go binary           │   │
│   │   - Email parse  │   │    -- File Runner → CSV       │   │
│   │   - Owner disc.  │   │                              │   │
│   └──────────────────┘   └──────────────────────────────┘   │
│         ↓ (enriched)                   ↓ (raw CSV)          │
│   ┌─────────────────────────────────────────────────────┐   │
│   │  Python Ingestion (normalization + dedupe)         │   │
│   └─────────────────────────────────────────────────────┘   │
│                           ↓                                   │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  Email Engine                                         │   │
│  │  - Composer (Italian)                                │   │
│  │  - QA gate (language, placeholders, link spam)      │   │
│  │  - Shadow mode (approval queue)                      │   │
│  │  - Sending via SMTP (port 587)                      │   │
│  └─────────────────────────────────────────────────────┘   │
│                           ↓                                   │
│  Email through Hostinger SMTP                                  │
└─────────────────────────────────────────────────────────────┘
```

---

## Key Decisions Made

1. **Scraper Integration**: File Runner → CSV → Normalize → DB (not Google's internal DB)
2. **VM Binary Strategy**: User downloads ARM64 binary OR compiles on Windows (documented in SETUP.md)
3. **No Python LLM Dependency**: Runtime LLM free tiers via HTTP APIs only (no OpenRouter/Anthropic)
4. **SQLite for Development**: Easy migrations, but DB design structured for future Postgres move
5. **Single MongoDB-Scale VM**: Max 6 GB RAM, everything spins up/down as needed

---

## Next Steps (Phase 1)

These are explicitly defined in `docs/PLAN.md` under "Phase 1".

### Acceptance Criteria for Phase 1
> Scrape one niche in Milan and see deduped leads in the dashboard.

### Tasks to Complete
1. Create Alembic migration for all Phase 0 data models
2. Create scraper CSV parser + normalization + dedupe logic
3. Write `scripts/run-scraper.py` - wrapper for Go binary
4. Define Italian niche keywords (home trades, beauty, restaurants, shops, clinics)
5. Create `config/cities.yaml` - top 100 Italian cities, priority ranking
6. Build Jinja2 + HTMX dashboard (login + leads table + scraping matrix)
7. Write unit tests for CSV parser, normalization, dedupe

---

## What Was NOT Covered (Phase 0 Scope)

- Detailed DB migration SQL (will do in Phase 1)
- Email composition templates (Phase 4)
- Website audit rules (Phase 2)
- LLM gateway implementation (Phase 3)
- Sending engine logic (Phase 4)
- IMAP polling (Phase 5)
- Full CRM features (Phase 6)

---

## Documentation Created

- `docs/PLAN.md` - Full implementation plan, phase-by-phase breakdown
- `docs/DECISIONS.md` - (to be filled during implementation)
- `.env.example` - Template for all environment variables
- `docs/PHASE0_SUMMARY.md` - This file
- `requirements.txt` - Python dependencies

---

## Immediate User Action Required

1. Review `docs/PLAN.md` for full technical details
2. Decide on ARM64 binary strategy:
   - Option A: Download pre-built binary from GitHub releases (recommended)
   - Option B: Compile Go on Windows, then upload to VM
3. Provide email credentials when ready:
   - Hostinger or Namecheap SMTP/IMAP for `contact@daimoarc.com`
4. Confirm stack before I proceed to Phase 1

---

**Phase 0 Status**: COMPLETE ✓

Next command when ready: "Start Phase 1" or "Proceed with phase 1"