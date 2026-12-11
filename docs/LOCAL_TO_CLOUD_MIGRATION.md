# Local → Cloud Migration Guide

**Purpose:** Move from 2 months of local laptop testing to Oracle Cloud production with **zero data loss** and **zero broken links**.

---

## Prerequisites (Before Migration)

- [ ] Local testing complete, ready to go live
- [ ] Oracle VM provisioned (ARM64, Milan, Ubuntu 22.04, 6 GB RAM)
- [ ] DNS A records created: `crm.daimoarc.com` → VM IP, `preview.daimoarc.com` → VM IP
- [ ] SPF/DKIM/DMARC configured for `daimoarc.com`
- [ ] Mailbox credentials ready (SMTP 587/465, IMAP 993)
- [ ] LLM API keys ready (Gemini, Groq, OpenRouter)
- [ ] Production Telegram bot created + `/start` bound (different from local test bot)

---

## Migration Steps

### 1. Stop Local Services
```bash
# On laptop
cd G:\claude-free\DaimoLeadsArc
./scripts/dev_stop.sh
```

### 2. Create Final Local Backup
```bash
./scripts/dev_backup.sh
# Creates: ./backups/daimo_YYYYMMDD_HHMMSS.db + logs_YYYYMMDD_HHMMSS.tar.gz
```

### 3. Copy Data to Oracle VM
```bash
# From laptop (PowerShell/Git Bash)
scp data/daimo.db ubuntu@<VM_IP>:/tmp/
scp -r static/mockups/ ubuntu@<VM_IP>:/tmp/
scp backups/daimo_<LATEST>.db ubuntu@<VM_IP>:/tmp/
```

### 4. On Oracle VM: Place Files
```bash
ssh ubuntu@<VM_IP>

# Database
sudo mkdir -p /var/lib/daimo
sudo mv /tmp/daimo.db /var/lib/daimo/daimo.db
sudo chown daimo:daimo /var/lib/daimo/daimo.db

# Mockups
sudo mkdir -p /opt/daimo/static
sudo mv /tmp/mockups /opt/daimo/static/mockups
sudo chown -R daimo:daimo /opt/daimo/static/mockups

# Keep backup copy
mkdir -p /opt/daimo/backups
mv /tmp/daimo_<LATEST>.db /opt/daimo/backups/
```

### 5. Update `.env` on VM for Production URLs
```bash
cd /opt/daimo
sudo -u daimo cp .env.example .env
sudo -u daimo vim .env  # Edit with production values
```

**Required changes:**
```env
# URLs — MUST CHANGE
BASE_URL=https://crm.daimoarc.com
MOCKUP_BASE_URL=https://preview.daimoarc.com

# Telegram — USE PRODUCTION BOT TOKEN (different from local)
TELEGRAM_BOT_TOKEN=<production_bot_token>
TELEGRAM_CHAT_ID=<bound_chat_id_from_production_bot>

# All other credentials (SMTP, IMAP, LLM keys) — same as local
```

### 6. Run Migrations (if any)
```bash
cd /opt/daimo
sudo -u daimo /opt/daimo/venv/bin/alembic upgrade head
```

### 7. Configure Caddy
```bash
sudo cp /opt/daimo/docs/Caddyfile /etc/caddy/Caddyfile
sudo systemctl reload caddy
# Wait 30-60s for Let's Encrypt certs
```

### 8. Install & Start systemd Services
```bash
sudo cp /opt/daimo/scripts/daimo-*.service /etc/systemd/system/
sudo cp /opt/daimo/scripts/daimo-backup.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now daimo-web daimo-jobs daimo-backup.timer
```

### 9. Verify Go-Live Checklist
- [ ] `https://crm.daimoarc.com` loads, login works
- [ ] `https://preview.daimoarc.com/p/<slug>` serves mockup (test with existing slug)
- [ ] Telegram `/status` responds
- [ ] Test email send (DRY_RUN) → check `haris1179sultan@gmail.com`
- [ ] Mockup links in sent emails use `https://preview.daimoarc.com/p/...`
- [ ] Unsubscribe links use `https://crm.daimoarc.com/unsubscribe/...`
- [ ] Backup timer active: `systemctl list-timers | grep daimo`

---

## Critical Data Consistency Rules

### ✅ What Migrates 1:1 (No Changes Needed)
| Data | Reason |
|------|--------|
| `companies`, `contacts`, `website_audits`, `lead_scores` | Pure business data, no environment-dependent fields |
| `campaigns`, `sequences`, `email_variants` | Configuration only |
| `outbound_messages` | `mockup_url` uses `MOCKUP_BASE_URL` setting (updated in step 5) |
| `inbound_messages` | No environment-dependent fields |
| `suppression_list` | Pure email list |
| `mockups` | `html_path` is **relative** (`mockups/<slug>.html`) — works both places |
| `mockup_visits` | Pure analytics |
| `deals`, `projects`, `payments`, `retainers`, `tasks` | Pure CRM data |
| `settings` table | `BASE_URL` / `MOCKUP_BASE_URL` updated via `.env` on startup |
| `llm_usage`, `system_events`, `job_runs` | History only |

### ⚠️ Settings That Auto-Update from `.env`
On application startup, these settings are synced from `.env`:
- `BASE_URL` → `https://crm.daimoarc.com`
- `MOCKUP_BASE_URL` → `https://preview.daimoarc.com`
- `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID`
- All SMTP/IMAP/LLM credentials

### ❌ What Does NOT Migrate (By Design)
| Data | Reason |
|------|--------|
| Local Telegram bot binding | Different bot token in production |
| Local backup files | Replaced by cloud backup system |
| Log files | Fresh start in cloud |

---

## URL Configuration in Code

All link generation uses the settings system:

```python
# apps/api/database.py (Settings model) + apps/dashboard/main.py (get_settings)
# On startup, these are loaded from .env into the settings table

# Email composer (apps/email/composer.py):
mockup_url = f"{settings.MOCKUP_BASE_URL}/p/{mockup.slug}"
unsubscribe_url = f"{settings.BASE_URL}/unsubscribe/{token}"

# Mockup generator (apps/mockups/generator.py):
# html_path stored as relative: "mockups/<slug>.html"
# Serving:
#   Local:   FastAPI StaticFiles(mount="/static", directory="./static") → /static/mockups/<slug>.html
#   Cloud:   Caddy root /opt/daimo/static → /p/<slug> rewrites to /mockups/<slug>.html
```

**Caddy rewrites for mockups:**
```caddyfile
preview.daimoarc.com {
    root * /opt/daimo/static
    @mockup path /p/*
    rewrite @mockup /mockups{uri}
    file_server
}
```

---

## Rollback Plan (If Cloud Deploy Fails)

```bash
# On VM: stop services
sudo systemctl stop daimo-web daimo-jobs

# Restore local DB from backup (if needed)
sudo cp /opt/daimo/backups/daimo_<BACKUP>.db /var/lib/daimo/daimo.db

# Resume local testing on laptop
./scripts/dev_start.sh
```

---

## Post-Migration Verification (Day 1)

| Check | Command / Action |
|-------|------------------|
| Dashboard accessible | Browser: `https://crm.daimoarc.com` |
| Mockup preview works | Click mockup link in any lead detail |
| Email sending works | DRY_RUN test send to `haris1179sultan@gmail.com` |
| Unsubscribe works | Click unsubscribe link in test email |
| Telegram alerts work | Send `/status` to production bot |
| IMAP polling works | Check `inbound_messages` table after reply |
| Backups running | `systemctl status daimo-backup.timer` |
| Disk/RAM OK | `df -h`, `free -h` |

---

## Files Created for This Migration

| File | Purpose |
|------|---------|
| `docs/LOCAL_TO_CLOUD_MIGRATION.md` | This guide |
| `scripts/dev_start.sh` | Start local stack (web + scheduler + mockups) |
| `scripts/dev_stop.sh` | Stop local stack |
| `scripts/dev_backup.sh` | Backup local DB + mockups |
| `scripts/dev_restore.sh` | Restore from local backup |
| `docs/Caddyfile` | Production Caddy config (copy to `/etc/caddy/`) |
| `scripts/daimo-web.service` | systemd unit for FastAPI |
| `scripts/daimo-jobs.service` | systemd unit for APScheduler |
| `scripts/daimo-backup.service` | systemd unit for nightly backup |
| `scripts/daimo-backup.timer` | systemd timer (daily 03:00) |

---

## Decision Log Reference

- **BRIEF.md §18** — Updated with deployment strategy table
- **docs/DECISIONS.md** — Records: "Local-first deployment for 2 months; configurable BASE_URL/MOCKUP_BASE_URL for seamless migration; separate Telegram bots for local vs prod"