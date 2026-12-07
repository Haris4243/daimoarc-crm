# Phase 6 Implementation Plan: Complete CRM

## Overview
Build the complete CRM: deals Kanban, projects, milestones, payments, retainers, tasks/reminders, overview stats, health page, settings page, CSV export.

---

## Database Models (already exist from Phase 4/5)
- `Deal` - deals with stages, value, services
- `DealStageHistory` - stage change history
- `Project` - projects linked to deals
- `ProjectMilestone` - milestones with due dates
- `Payment` - payments (deposit/milestone/final/retainer)
- `Retainer` - monthly retainers with renewals
- `Task` - tasks (auto-generated + manual)
- `Note` - unified activity timeline

---

## Components to Build

### 1. Deals Kanban (`apps/dashboard/deals.py` + templates)
- **Pages**:
  - `/deals` - Kanban board (Interested → Call Scheduled → Proposal Sent → Won / Lost)
  - `/deals/{deal_id}` - Deal detail with timeline, services, value, notes
  - `/deals/create` - Create deal from interested reply
- **Features**:
  - Drag-drop stage changes (HTMX)
  - Auto-create from interested/question replies
  - Reminders: no activity 3 days on Interested, proposal sent 5 days no answer
  - Value tracking per service (website/SEO/ads/AI/maintenance)

### 2. Projects (`apps/dashboard/projects.py` + templates)
- **Pages**:
  - `/projects` - List with status, due dates, progress
  - `/projects/{project_id}` - Project detail with milestones, payments, retainers
  - `/projects/create` - Convert won deal to project
- **Features**:
  - Onboarding checklist
  - Milestones with due dates, deliverable links
  - Domain/hosting notes (no passwords stored)
  - Status: onboarding → in_delivery → review → live → on_hold → cancelled

### 3. Payments (`apps/dashboard/payments.py` + templates)
- **Pages**:
  - `/payments` - All payments with filters (pending/paid/overdue)
  - `/payments/{payment_id}` - Payment detail
- **Features**:
  - Kinds: deposit, milestone, final, retainer
  - Reminders for overdue
  - Free-text invoice reference (no invoice generation)
  - Revenue summaries, MRR from retainers

### 4. Retainers (`apps/dashboard/retainers.py` + templates)
- **Pages**:
  - `/retainers` - Active/paused/cancelled retainers
  - Renewal reminders at 14 and 3 days before renewal
  - Monthly amount, service type, next charge date

### 5. Tasks & Reminders (`apps/dashboard/tasks.py` + templates)
- **Pages**:
  - `/tasks` - My tasks (filterable by due date, related entity)
  - Auto-generated tasks from: interested reply (reply within 24h), proposal sent, overdue payment, retainer renewal
  - Manual task creation
  - Due dates, completion tracking

### 6. Overview Dashboard (`apps/dashboard/overview.py` - enhance existing)
- **Enhance `/` dashboard**:
  - Funnel: scraped → qualified → validated → queued → contacted → replied → interested → call → won
  - Today's sends vs cap, reply rate, bounce rate
  - Pipeline value (sum of deal values by stage)
  - Revenue this month, MRR from retainers
  - Alerts panel (auto-pause, high bounce, queue waiting, etc.)

### 7. Health Page (`apps/dashboard/health.py` + templates)
- **Pages**:
  - `/health` - Services status, job runs, error log
  - LLM usage and provider status
  - DNS check card (SPF/DKIM/DMARC)
  - Sending caps, bounce monitor
  - Disk/RAM usage
  - Last backup timestamp

### 8. Settings Page (`apps/dashboard/settings.py` + templates)
- **Pages**:
  - `/settings` - All thresholds, caps, windows, weights, keyword lists
  - Shadow mode toggle, kill switch
  - Provider order for LLM gateway
  - Notification toggles
  - All changes logged to `system_events`

### 9. CSV Export (`apps/dashboard/export.py`)
- **Endpoint**: `/export/companies.csv`
- **Columns**: company + primary contact + latest status + latest outbound/inbound summary
- Flat view for external CRM import

---

## Templates to Create

```
apps/dashboard/templates/
├── deals/
│   ├── kanban.html          # Kanban board
│   ├── detail.html          # Deal detail
│   └── create.html          # Create deal
├── projects/
│   ├── list.html            # Projects list
│   ├── detail.html          # Project detail with milestones
│   └── create.html          # Create project
├── payments/
│   ├── list.html            # Payments list
│   └── detail.html          # Payment detail
├── retainers/
│   ├── list.html            # Retainers list
│   └── detail.html          # Retainer detail
├── tasks/
│   ├── list.html            # Tasks list
│   └── detail.html          # Task detail
├── overview/
│   └── stats_cards.html     # Stats cards partial (HTMX)
├── health/
│   └── index.html           # Health page
├── settings/
│   └── index.html           # Settings page
└── export/
    └── (no template - CSV download)
```

---

## Implementation Order

1. **Deals Kanban** - Core CRM, builds on Phase 5 interested replies
2. **Projects** - Converts won deals to delivery tracking
3. **Payments + Retainers** - Revenue tracking
4. **Tasks** - Reminders and auto-generated tasks
5. **Overview Enhancement** - Funnel, pipeline, revenue
6. **Health Page** - System monitoring
7. **Settings Page** - Configurable everything
8. **CSV Export** - Data portability
9. **Integration Tests** - Full CRM cycle

---

## Acceptance Criteria (from BRIEF.md §20)

> "Phase 6: Complete CRM: deals Kanban, projects, milestones, payments, retainers, tasks/reminders, overview stats, health page, settings page, CSV export."

**Test scenario**:
1. Interested reply → auto-create deal in "Interested" stage
2. Move deal through Kanban: Interested → Call Scheduled → Proposal Sent → Won
3. Convert won deal to project with milestones
4. Add payments (deposit, milestone, final)
5. Add retainer with renewal reminders
6. Verify overview shows pipeline value, revenue, MRR
7. Verify health page shows all systems
8. Verify settings page edits persist
9. Export CSV and verify columns

---

## Dependencies
- No new external dependencies (uses existing: FastAPI, HTMX, SQLAlchemy, APScheduler)
- Charting: simple inline SVG or lightweight JS (no heavy libs)

---

## Files to Create/Modify

```
apps/dashboard/
├── deals.py                 # NEW - Deals router
├── projects.py              # NEW - Projects router
├── payments.py              # NEW - Payments router
├── retainers.py             # NEW - Retainers router
├── tasks.py                 # NEW - Tasks router
├── overview.py              # MODIFY - Enhance existing dashboard_home
├── health.py                # NEW - Health router
├── settings.py              # NEW - Settings router
├── export.py                # NEW - CSV export router
└── templates/
    ├── deals/
    ├── projects/
    ├── payments/
    ├── retainers/
    ├── tasks/
    ├── overview/
    ├── health/
    ├── settings/
    └── (base.html already exists)

tests/
└── test_phase6_integration.py   # NEW
```