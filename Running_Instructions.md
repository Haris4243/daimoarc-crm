# Local Development Instructions

## Overview

This document explains how to run DaimoArc CRM system locally on your laptop for testing and development.

---

## ✅ One-Time Setup

### 1. Create Virtual Environment (ONE TIME)
```powershell
cd G:\claude-free\DaimoLeadsArc

# Create virtual environment (once)
python -m venv .venv

# Activate it (every new session needs this)
.venv\Scripts\Activate.ps1  # PowerShell
# OR for Git Bash:
# source .venv/Scripts/activate
```

### 2. Install Dependencies (ONE TIME)
```powershell
# Install all dependencies
pip install -e ".[dev]"
```

### 3. Set Up Environment File (ONE TIME)
```powershell
# Copy example file
copy .env.example .env    # PowerShell
# OR in Git Bash:
# cp .env.example .env

# Edit .env with your settings:
notepad .env  # PowerShell
# OR:
vim .env     # Git Bash
```

**Minimum required settings** in `.env`:
```env
DATABASE_URL=sqlite+ai:///./daimo.db
BASE_URL=http://localhost:8001
MOCKUP_BASE_URL=http://localhost:8002
DRY_RUN=true
TEST_EMAIL=true
RECIPIENT_OVERRIDE=your-email@gmail.com
DEBUG=true
```

### 4. Run Database Migrations (ONCE)
```powershell
# Initialize database schema
alembic upgrade head

# Create initial database tables
python -c "import asyncio; from apps.api.database import init_db; asyncio.run(init_db())"
```

---

## 🔄 Daily Startup (EVERY TIME YOU START)

### Simple Command to Start Everything
```bash
# One line starts all services!
bash scripts/dev_start.sh
```

### What This Does:
1. Creates needed directories (`data/`, `logs/`, `static/mockups/`)
2. Initializes database connection
3. Starts 3 services in background:
   - **Mockup server** (port 8002) - serves mockup previews
   - **Web/API server** (port 8001) - main dashboard
   - **Scheduler** (background) - email sending, IMAP poller, etc.

### Dashboard Access
```
http://localhost:8001
```

---

## 🛑 Stopping Services

```bash
# Stop all services cleanly
bash scripts/dev_stop.sh

# OR manually kill by PID files
taskkill /F /PID $(Get-Content logs/web.pid)
taskkill /F /PID $(Get-Content logs/mockups.pid)
taskkill /F /PID $(Get-Content logs/scheduler.pid)

# OR just close the terminals
```

---

## 📊 Data That Persists Between Runs

These files stay on your laptop and are NOT recreated:
- `daimo.db` - Your main SQLite database (leads, emails, jobs, settings)
- `data/` - Enriched company data
- `static/mockups/` - Generated mockup files
- `logs/` - Log files (useful for debugging)
- `backups/` - Daily database backups
- `.env` - Your configuration (edited file)

**You can safely stop and restart** - all your data stays!

---

## 🔄 When You Make Code Changes

```powershell
# PowerShell - restart web server to pick up changes
# Kill and restart:
taskkill /F /PID $(Get-Content logs/web.pid) 2>$null
.venv\Scripts\uvicorn.exe apps.api.main:app --host 0.0.0.0 --port 8001 --reload

# Or just: Close terminal, run dev_start.sh again
```

---

## 📋 Complete Workflow

```powershell
# 1. ONE-TIME SETUP (done once):
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
copy .env.example .env
# edit .env with your preferences

# 2. RUN DATABASE MIGRATIONS (once)
alembic upgrade head
python -c "import asyncio; from apps.api.database import init_db; asyncio.run(init_db())"

# 3. START DEVELOPMENT (every day)
bash scripts/dev_start.sh

# 4. VIEW DASHBOARD
# Open browser: http://localhost:8001

# 5. STOP WHEN DONE
bash scripts/dev_stop.sh

# 6. MAKE CODE CHANGES? Just restart:
bash scripts/dev_start.sh  # Services restart automatically
```

---

## 🎯 What Actually Happens When You Start

```
STARTUP FLOW:
┌────────────────────────────────────────────┐
│ 1. bash scripts/dev_start.sh              │
│ 2. Check .env exists                      │
│ 3. Create data/, logs/, static/mockups/   │
│ 4. Initialize database (if needed)        │
│ 5. Start mockup server (port 8002)        │
│ 6. Start web/API server (port 8001)       │
│ 7. Start scheduler (background jobs)      │
│                                            │
│ All services → RUNNING!                    │
│                                              │
│ Access at: http://localhost:8001          │
└────────────────────────────────────────────┘
```

---

## 📊 Services Running (Every Startup)

| Service | Port | What it does |
|---------|------|--------------|
| **Web/API** (`uvicorn apps.api.main:app`) | 8001 | Main dashboard, API endpoints |
| **Mockup server** (`uvicorn apps.mockups.static_server:app`) | 8002 | Serves preview pages |
| **Scheduler** (`python -m apps.scheduler.run`) | - | Background jobs (cron-like) |

---

## ⚠️ Note on Scraper Data

On Windows, the scraper generates **realistic mock data** for testing. This is perfect for development and will work seamlessly for a month of local testing.

When you migrate to Oracle VM, install the Google Maps scraper binary for real data.