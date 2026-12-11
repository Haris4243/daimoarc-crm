# Technical Decisions Log

## Decision 1: Google Maps Scraper Integration Method

**Status**: CONFIRMED

**Decision**: Use the official gosom/google-maps-scraper binary as an external component via Docker, with a Python adapter layer.

**Rationale**:
- Binary is pre-built for ARM64 (Oracle Cloud Always Free uses aarch64)
- Docker approach allows Playwright browser dependencies to be bundled
- Python can easily invoke Docker and parse CSV output
- Easier to debug and monitor individual jobs

**Alternatives Considered**:
- Building from source: Requires Go installation, more setup
- Using MCP client: Not suitable for automated batch scraping

**Reference**: gosom/google-maps-scraper repo - verified ARM64 binary available

## Decision 2: Database Choice - SQLite with Migration Path

**Status**: CONFIRMED

**Decision**: Use SQLite in WAL mode via SQLAlchemy 2.x, designed for future migration to PostgreSQL.

**Rationale**:
- Zero cost - no managed database fees
- WAL mode supports concurrent readers
- SQLAlchemy abstract ORM makes migration straightforward
- Single file for easy backup

**Alternatives Considered**:
- PostgreSQL on Oracle VM: Overkill for single-user system
- TimescaleDB: Unnecessary for this use case

**Implementation**: No SQLite-specific features; use standard SQLAlchemy patterns

## Decision 3: Job Queue - APScheduler over External Queue

**Status**: CONFIRMED

**Decision**: Use APScheduler with SQLite job store instead of Redis/Celery.

**Rationale**:
- Zero additional dependencies
- SQLite job store persists schedule across restarts
- Simpler to deploy and debug
- RAM-constrained environment (6GB total)

**Alternatives Considered**:
- RQ with Redis: Requires Redis, more memory
- Dramatiq with RabbitMQ: More complexity, more memory

## Decision 4: HTML Parsing - selectolax over BeautifulSoup

**Status**: CONFIRMED

**Decision**: Use selectolax (html5lib-compatible parser) for website crawling.

**Rationale**:
- Faster than BeautifulSoup for simple parsing
- Lower memory footprint
- Good for extracting emails and contact info

**Implementation**: Fallback to BeautifulSoup for complex pages when needed

## Decision 5: Playwright Usage

**Status**: CONFIRMED

**Decision**: Use Playwright sparingly - only when httpx/selectolax cannot handle JS-rendered content.

**Rationale**:
- RAM-intensive (Chromium + browser)
- Mockups need lightweight CSS-based visuals
- Mockup generator uses static templates, not screenshots

**Use Cases**:
- Website audits for JS-heavy sites (limited)
- Mockup generation with interactive elements (none planned - static HTML)

## Decision 6: Email Sending Constraints

**Status**: CONFIRMED

**Decision**: All sending through mailbox host's SMTP on port 587 (STARTTLS) or 465 (SSL), never direct from Oracle IP.

**Rationale**:
- Oracle blocks outbound SMTP port 25
- Hosting provider SMTP is configured for their domain reputation
- Single sender identity: contact@daimoarc.com

## Decision 7: Mockup Generation Approach

**Status**: CONFIRMED

**Decision**: Generate static HTML mockups with CSS-only layouts, populated with business data and LLM-generated Italian copy.

**Rationale**:
- Very low storage (~ few KB per mockup)
- No image processing needed
- Easy to host with Caddy
- Avoids copyright issues with no scraped images

**Template Design**:
- 5 niche templates (trades, beauty/wellness, restaurant, shop, clinic)
- CSS-based visuals, gradients, placeholders
- Small bundle of free-license icons

## Decision 8: Shadow Mode Implementation

**Status**: CONFIRMED

**Decision**: Shadow mode ON by default. All composed emails wait in approval queue for first 50 sends.

**Rationale**:
- Critical for cold email deliverability
- Allows human review of Italian language quality
- QA gate prevents spammy content

**Implementation**:
- ApprovalQueue table model
- Dashboard page for approve/edit/reject
- Auto-promote after 50 approved sends

## Decision 9: LLM Gateway Provider Order

**Status**: CONFIRMED

**Decision**: Primary: Gemini Flash → Fallback: Groq → Third: OpenRouter → Last: Ollama (local)

**Rationale**:
- Gemini Flash is free and high quality
- Groq fast and reliable
- OpenRouter as catch-all
- Ollama for offline fallback (limited by RAM)

**Implementation**:
- Read provider order from settings at runtime
- Automatic failover on 429/5xx/quota errors
- Response caching keyed by prompt hash

## Decision 10: File Structure

**Status**: CONFIRMED

```
G:\claude-free\DaimoLeadsArc/
├── apps/
│   ├── api/           # Database models, services
│   ├── dashboard/     # FastAPI app, Jinja2 templates
│   └── scripts/       # CLI tools, scraper adapter
├── docs/
│   ├── PLAN.md
│   ├── DECISIONS.md
│   ├── SETUP.md
│   └── ARCHITECTURE.md
├── tests/
│   ├── unit/
│   └── integration/
├── alembic/           # Database migrations
├── mocks/             # Free-license assets for mockups
├── prompts/           # LLM prompt templates
├── .env.example       # Environment template
├── .claude/           # Claude settings
└── pyproject.toml     # Python dependencies
```

## Decision 11: Testing Strategy

**Status**: CONFIRMED

**Unit Tests Required**:
- Normalization functions (phone, domain, address)
- Deduper logic
- Website type classification
- Email extraction (obfuscations)
- Owner name extraction
- Scoring/filter logic
- QA gate rules
- Sequence scheduling (business days, holidays)
- Suppressions enforcement

**Integration Test**:
- Full lead cycle: lead → email → sent → reply → deal
- Use fake SMTP/IMAP server

## Decision 12: Suppression List Implementation

**Status**: CONFIRMED

**Decision**: Hard delete not allowed. Suppression reasons logged with source.

**Rationale**:
- GDPR compliance
- Audit trail
- Cannot be undone, only added to

**Implementation**: Permanent table, never deleted, only added to

---

## Shortcuts and Technical Debt (ponytail shortcuts)

Documented technical compromises that may need revisiting:

None yet - starting fresh implementation
## Decision 13: SQLAlchemy Model Structure

**Status**: CONFIRMED

**Decision**: Use SQLAlchemy 1.x legacy style with `declarative_base()` from `base.py`, avoiding duplicates.

**Rationale**:
- Alembic migrations compatible with this approach
- Simpler for legacy patterns
- Base class already defined in `base.py`

**Implementation Notes**:
- Removed duplicate `Base = declarative_base()` declarations from crm.py
- Removed unused `declarative_base` imports from all model files (companies.py, contacts.py, cities.py, lead_scores.py, mockups.py, suppression_list.py, website_audits.py)
- Fixed duplicate `Any` import in system.py
- Fixed duplicate `DealStage` entry in `__all__` in __init__.py


## Decision 14: Local-First Deployment Strategy (2-Month Local Dev → Oracle Cloud)

**Status**: CONFIRMED

**Decision**: Develop and test locally for 2 months on laptop, then migrate to Oracle Cloud ARM64 VM. All configuration via BASE_URL/MOCKUP_BASE_URL settings for seamless migration.

**Rationale**:
- Faster iteration cycle locally (no SSH, no cloud costs during development)
- Zero monthly spend requirement met
- Identical business logic runs both locally and in cloud
- SQLite database portable via scp
- Mockup HTML files are self-contained (inline CSS, relative paths)

**Key Implementation Details**:
- **Local URLs**: `BASE_URL=http://localhost:8001`, `MOCKUP_BASE_URL=http://localhost:8002`
- **Cloud URLs**: `BASE_URL=https://crm.daimoarc.com`, `MOCKUP_BASE_URL=https://preview.daimoarc.com`
- **Settings sync**: `.env` values propagate to database on startup via `apps/api/settings_sync.py`
- **All link generation uses settings**: unsubscribe links, mockup preview URLs, email content links
- **Database path**: `./daimo.db` locally, `/var/lib/daimo/daimo.db` on VM
- **Mockup storage**: `./static/mockups/` locally, `/opt/daimo/static/mockups/` on VM (served by Caddy)
- **Process management**: Manual scripts locally (`dev_start.sh`, `dev_stop.sh`), systemd in cloud
- **Reverse proxy**: None locally (direct FastAPI), Caddy with auto-HTTPS in cloud
- **HTTPS**: HTTP only locally (or mkcert), mandatory HTTPS via Caddy in cloud
- **Telegram**: Separate test bot locally, production bot in cloud (never run both)
- **IMAP/SMTP**: Same mailbox host credentials both environments — **never run simultaneously**

**Files Created for This Decision**:
- `docs/LOCAL_TO_CLOUD_MIGRATION.md` — Step-by-step migration guide
- `docs/SETUP.md` — Complete Oracle VM setup guide
- `docs/Caddyfile` — Production Caddy configuration
- `scripts/daimo-web.service` — systemd unit for FastAPI
- `scripts/daimo-jobs.service` — systemd unit for APScheduler
- `scripts/daimo-backup.service` — systemd unit for daily backup
- `scripts/daimo-backup.timer` — systemd timer (daily 03:00)
- `scripts/hardening.sh` — System hardening (UFW, fail2ban, SSH, kernel)
- `scripts/install_daimo.sh` — Application installation script
- `scripts/daily_backup.sh` — Production backup script
- `scripts/restore_backup.sh` — Production restore script
- `scripts/check_health.sh` — Health check script
- `scripts/dev_backup.sh` — Local backup (updated for correct DB path)
- `scripts/dev_restore.sh` — Local restore (updated for correct DB path)

