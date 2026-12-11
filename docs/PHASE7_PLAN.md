# Phase 7 Implementation Plan: Deployment to Oracle VM

## Overview
Full production deployment: systemd services, Caddy reverse proxy with auto HTTPS, backups with restore test, hardening, and go-live checklist.

---

## Acceptance Criteria
> From a clean Oracle ARM VM, following docs/SETUP.md, I can: log in to crm.daimoarc.com, see scraped and enriched Italian leads ranked by tier and score, approve my first 50 AI-written Italian emails with English translations and live mockup links, watch the system send and follow up automatically within caps and windows, get Telegram/email alerts when someone replies, answer interested leads from the dashboard, and track the deal through to a won project with milestones, payments and retainers.

---

## Prerequisites (Manual Oracle VM Setup)

### 1. Oracle Cloud VM Provisioning
- 1x Always Free ARM VM (aarch64) in Milan region
- Minimum: 6 GB RAM, 1 vCPU, 40 GB disk
- Operating system: Ubuntu 22.04 LTS ARM64

### 2. Ingress Rules (Oracle Cloud Console)
- HTTP (80): allow from 0.0.0.0/0
- HTTPS (443): allow from 0.0.0.0/0

### 3. DNS Configuration (DNS Provider)
- A record: `crm.daimoarc.com` → VM public IP
- A record: `preview.daimoarc.com` → VM public IP

### 4. DNS Records for daimoarc.com
- **SPF** (TXT):
  ```
  v=spf1 include:_spf.hostinger.com ~all
  ```
- **DKIM** (TXT in DomainKeys selector):
  ```
  v=DKIM1; k=rsa; p=... (get from your DNS host)
  ```
- **DMARC** (TXT):
  ```
  v=DMARC1; p=none; rua=mailto:contact@daimoarc.com; ruf=mailto:contact@daimoarc.com
  ```
  **Step:** Start with `p=none`, migrate to `p=quarantine` → `p=reject` gradually.

### 5. User Credentials for Phase 7
- Mailbox SMTP/IMAP credentials (Hostinger or Namecheap, contact@daimoarc.com)
- LLM API keys: Google Gemini, Groq, OpenRouter (league of free tiers)
- Telegram bot token + chat_id (bind via /start)
- Strong admin password for dashboard (securely stored in VM)

---

## Implementation Steps

### 1. Basic System Hardening (`scripts/hardening.sh`)
```bash
# Enable UFW (firewall)
ufw default deny incoming
ufw default allow outgoing
ufw allow 22/tcp     # SSH
ufw allow 80/tcp     # HTTP
ufw allow 443/tcp    # HTTPS
ufw --force enable

# Install fail2ban
apt install fail2ban -y

# Security settings
echo "PermitRootLogin no" >> /etc/ssh/sshd_config
echo "PasswordAuthentication no" >> /etc/ssh/sshd_config
systemctl restart sshd

# Disable root login in Ubuntu default
sed -i 's/StrictHostKeyChecking ask/StrictHostKeyChecking accept-new/' /etc/ssh/ssh_config
```

### 2. Python Environment Installation (`scripts/install_daimo.sh`)
```bash
# Create non-root user
adduser --disabled-password --gecos "" daimo

# Clone repo
sudo -u daimo git clone https://github.com/Haris4243/daimoarc-crm.git /opt/daimo
cd /opt/daimo

# Create virtual env
sudo -u daimo python3 -m venv /opt/daimo/venv
sudo -u daimo /opt/daimo/venv/bin/pip install -r requirements.txt

# Set up env file (create .env)
sudo -u daimo cp .env.example .env
# Edit .env manually with real credentials
sudo chown daimo:daimo .env

# Install system dependencies
apt install -y libcurl4-openssl-dev libssl-dev pkg-config
# Install Go compiler (for scraped binary ARM64 if needed)
```

### 3. Database Setup (`scripts/setup_database.sh`)
```bash
cd /opt/daimo
sudo -u daimo /opt/daimo/venv/bin/alembic upgrade head

# Create database directory
mkdir -p /var/lib/daimo
sudo chown daimo:daimo /var/lib/daimo

# Add to /etc/fstab if DB on persistent storage (not needed on Oracle Always Free with ephemeral disk)
# Set SQLite WAL mode as default in database.py schema
```

### 4. Caddy Configuration (`/etc/caddy/Caddyfile`)
```
daimoarc.com {
    respond "Redirecting to crm" 308
}

crm.daimoarc.com {
    reverse_proxy localhost:8001
    header {
        X-Frame-Options DENY
        X-Content-Type-Options nosniff
    }
}

preview.daimoarc.com {
    root * /opt/daimo/static/mockups
    file_server
    header {
        X-Frame-Options DENY
        X-Content-Type-Options nosniff
    }
    tls daimoarc.com {
        dns cloudflare
    }
}
```

### 5. systemd Service Files (`/etc/systemd/system/daimo*.service`)
- `daimo-web.service` — FastAPI dashboard (port 8001)
- `daimo-jobs.service` — APScheduler workers (continuous background tasks)
- `daimo-backup.service` — Nightly backup job
- `daimo-backup.timer` — Schedule backups daily at 03:00

**Example: `/etc/systemd/system/daimo-web.service`**
```ini
[Unit]
Description=DaimoArc CRM Web Dashboard
After=network.target

[Service]
Type=simple
User=daimo
Group=daimo
WorkingDirectory=/opt/daimo
Environment="PATH=/opt/daimo/venv/bin"
ExecStart=/opt/daimo/venv/bin/uvicorn apps.dashboard.main:app --host 0.0.0.0 --port 8001 --workers 2
Restart=always
RestartSec=10

# Security settings
CapabilityBoundingSet=CAP_IPC_LOCK CAP_NET_BIND_SERVICE
NoNewPrivileges=true
PrivateTmp=true

[Install]
WantedBy=multi-user.target
```

- `daimo-jobs.service` same as above but `ExecStart=/opt/daimo/venv/bin/apscheduler` (scheduler + workers)
- `daimo-backup.service` runs `/opt/daimo/scripts/daily_backup.sh` daily via `daily_backup.timer`

### 6. Backup Script (`scripts/daily_backup.sh`)
```bash
#!/bin/bash
set -e

DIR="/opt/daimo/backups"
DATE=$(date +%Y%m%d_%H%M%S)
SOURCE="/var/lib/daimo/daimo.db"
DB_BACKUP="$DIR/daimo_$DATE.db"
LOGS_BACKUP="$DIR/logs_$DATE.tar.gz"

# Create directories
mkdir -p "$DIR"
mkdir -p /opt/daimo/logs

# Compress existing DB (keep 7 daily copies)
if [ -f "$SOURCE" ]; then
    cp "$SOURCE" "$DB_BACKUP"
    # Keep only 7 daily backups
    ls -t "$DIR"/daimo_*.db 2>/dev/null | tail -n +8 | xargs -r rm
fi

# Rotate logs (keep 4 daily logs)
tar -czf "$LOGS_BACKUP" -C /opt/daimo/logs .
ls -t "$DIR"/logs_*.tar.gz 2>/dev/null | tail -n +5 | xargs -r rm

# Sync backups to persistent storage if available
# (not needed in Oracle Always Free with ephemeral disk unless using persistent block volume)
exit 0
```

### 7. Restore Script (`scripts/restore_backup.sh`)
```bash
#!/bin/bash
set -e

BACKUP_PATH="$1"
if [ -z "$BACKUP_PATH" ]; then
    echo "Usage: $0 <backup_path>"
    exit 1
fi

if [ ! -f "$BACKUP_PATH" ]; then
    echo "Backup file not found: $BACKUP_PATH"
    exit 1
fi

# Stop all services
systemctl stop daimo-web daimo-jobs

# Restore DB
cp "$BACKUP_PATH" /var/lib/daimo/daimo.db

# Restart services
systemctl start daimo-web daimo-jobs

echo "Database restored from: $BACKUP_PATH"
```

**Test restore** with a backup file after setup (document this in docs/SETUP.md).

### 8. Go-Live Checklist (`docs/SETUP.md`)
After all services are running, run through this checklist:

- [ ] **DNS records configured** (crm.daimoarc.com, preview.daimoarc.com)
- [ ] **HTTPS working** (Caddy auto-CT/auto-HTTPS via Let's Encrypt)
- [ ] **Dashboard accessible** at `https://crm.daimoarc.com`
- [ ] **Mockup preview pages** accessible at `https://preview.daimoarc.com/p/<slug>`
- [ ] **Login works** with strong password
- [ ] **Enrichment placeholder** (no real scrape yet)
- [ ] **Shadow mode ON** (Approval Queue enabled)
- [ ] **Constants in .env** verified:
  - [ ] IMAP_HOST, IMAP_USER, IMAP_PASSWORD
  - [ ] SMTP_HOST, SMTP_USER, SMTP_PASSWORD
  - [ ] TELEGRAM_BOT_TOKEN (bot bound with /start)
  - [ ] LLM API keys: GEMINI_API_KEY, GROQ_API_KEY (at least one)
  - [ ] DAIMOARC_DOMAIN=daimoarc.com
- [ ] **Sunsetting warning banner** added to all mockup pages
- [ ] **Backup test** run (`scripts/daily_backup.sh` output file exists)

### 9. System Monitoring (`/opt/daimo/scripts/check_health.sh`)
Simple health check script (run as systemd timer or cron):
```bash
#!/bin/bash

# Check services
for service in daimo-web daimo-jobs; do
    systemctl is-active --quiet $service || echo "DOWN: $service"
done

# Check disk
df -h | awk '$5+0 > 80 {print "WARN: Disk usage >80% on", $1, $5}')

# Check DB size
[ -f /var/lib/daimo/daimo.db ] && echo "DB: $(du -h /var/lib/daimo/daimo.db | cut -f1)"

exit 0
```

---

## Files to Create/Modify

```
scripts/
├── install_daimo.sh          # NEW - full install script
├── setup_database.sh          # NEW - DB setup
├── hardening.sh               # NEW - system hardening
├── daily_backup.sh            # NEW - backup job
├── restore_backup.sh          # NEW - restore from backup
├── check_health.sh            # NEW - health checks
└── gmaps_search_scraper.py    # EXISTING - may move to /opt/daimo/

/etc/systemd/system/
├── daimo-web.service          # NEW
├── daimo-jobs.service         # NEW
├── daimo-backup.service       # NEW
└── daimo-backup.timer         # NEW

/etc/caddy/
└── Caddyfile                  # MODIFY - add reverse proxy config

docs/
├── SETUP.md                   # NEW - step-by-step manual setup guide
└── PHASE7_PLAN.md             # THIS FILE
```

---

## Dependencies

- System: `ufw`, `fail2ban`, `caddy` (install via apt)
- Python: `uvicorn[standard]`, `apscheduler`, `dnspython`, `aioimaplib`, `zoneinfo` (already in requirements.txt)
- Optional: `swarm-viz` or `hgrep` for service visualization (not needed)

---

## Implementation Order

1. **Docs first** — Create `docs/SETUP.md` with full manual steps
2. **Hardening** — Run `scripts/hardening.sh` on the VM (once)
3. **Install script** — `scripts/install_daimo.sh` (one time)
4. **Services** — Create all `.service` files, enable/start them
5. **Caddy** — Configure reverse proxy
6. **Backups** — Test `daily_backup.sh`, verify rotation
7. **Restore test** — Run `restore_backup.sh` with a backup file
8. **Health checks** — Add `check_health.sh` timer
9. **Go-live checklist** — Run through all items in SETUP.md

---

## Risk Points

- **TLS certificate issues**: Caddy auto-HTTPS via Let's Encrypt, but the domain must have valid DNS pointing to the VM before certificates can be issued. If Oracle blocks outbound port 80/443, certificates won't auto-provision. Document fallback: manual cert upload or use a non-Oracle VPS with public IP reachable from Oracle (but this violates the "single VM" rule).
- **SQLite bell curve**: SQLite WAL handles concurrency well, but on a multi-core VM, having two FastAPI workers + scheduler workers might compete for DB file locks. We should disable `--workers > 1` initially to verify stability, then test with workers if needed.
- **Go scraper ARM64 binary**: If the ARM64 binary isn't pre-built for the exact OS version, the scraper runner service will fail. Document alternative: compile locally in Python with PyInstaller or use the Windows PC workflow as the official documented fallback.
- **Service latency during upgrades**: If we update code with `apt install -y python3.12` and services are running, they may try to start with the new version and fail mid-boot. Document: service checks for python3.12 in `ExecStart` and using `ConditionPathExists` in systemd units.
- **Backup persistence**: Oracle Always Free VM has ephemeral disk — data is lost if the VM is rebooted or recreated. If we choose to keep backups, we must add a persistent block volume (adds cost, but small). For v1, we accept ephemeral backups and document: "backups are lost on VM recreation — for production, backup to a separate persistent volume or cloud storage (e.g., S3, GCS)."

---

## Go-Live Instructions (Step-by-Step for Day 1)

1. **Boot the VM**, obtain its public IP
2. **Update Ubuntu** and install required packages:
   ```bash
   apt update && apt upgrade -y && apt install -y python3.12 python3-venv ufw fail2ban caddy
   ```
3. **Clone repo** and create user as shown in `scripts/install_daimo.sh`
4. **Fill `.env`** with all credentials (SMTP/IMAP/LLM/Telegram)
5. **Initialize DB**: `alembic upgrade head`
6. **Create systemd services** and start them: `systemctl enable --now daimo-web daimo-jobs daimo-backup.service`
7. **Configure Caddy** with the `crm.daimoarc.com` and `preview.daimoarc.com` blocks
8. **Set up DNS A records** in your DNS host to point to the VM's public IP
9. **Wait for TLS certificates** (Caddy auto-issues from Let's Encrypt)
10. **Visit https://crm.daimoarc.com** and log in
11. **Bind Telegram bot**: `/start` command in Telegram
12. **Verify shadow mode is ON** in Settings page
13. **Run go-live checklist** in SETUP.md

---

## Post-Go-Live Maintenance

- **Weekly**: Review backup logs, run `check_health.sh`
- **Monthly**: Update OS security patches (`apt upgrade`)
- **Quarterly**: Review Google Maps scraper binary, update if needed
- **Annually**: Consider moving from SQLite to Postgres for enterprise scale (no code changes at DB level, just schema migration)
- **Emergency**: If `daimo.db` is corrupted, restore from latest backup with `restore_backup.sh`, then restart services

---

## Acceptance Criteria Verification

To verify Phase 7 is complete, perform the following:

1. **Clean VM test**: Start with a fresh Oracle ARM VM, run `git clone` of the repo, follow `docs/SETUP.md` step-by-step
2. **Aspect 1 — Dashboard accessible**: Access `https://crm.daimoarc.com` with a browser, login with strong password
3. **Aspect 2 — Telegram integration**: Send `/start` to the bot, verify chat_id is logged in the dashboard Settings
4. **Aspect 3 — Mockup preview**: Generate a test mockup (via enrichment endpoint), preview at `https://preview.daimoarc.com/p/<slug>`, verify Sunsetting warning banner
5. **Aspect 4 — SMPT not blocked**: Send a test email via the sender module in DRY_RUN mode, ensure it reaches `haris1179sultan@gmail.com`. If port 25 is blocked by Oracle, verify messages are queued correctly for port 587/465.
6. **Aspect 5 — Backup integrity**: Run `scripts/daily_backup.sh` manually, verify backup files exist, then run `restore_backup.sh <backup_file>`, verify DB is restored.
7. **Aspect 6 — All Phase 6 features**: Verify the Dashboard pages (`/deals`, `/projects`, `/payments`, `/retainers`, `/tasks`, `/health`, `/settings`, `/export/companies.csv`) are working with sample data.

---

## Next Steps

After Phase 7 is complete:
- Create `PROJECT_STATUS.md` summarizing what's working, what's stubbed, and what manual steps remain
- Update `README.md` with deployment instructions
- Create a `docs/DEPLOYMENT_CHECKLIST.md` that combines SETUP.md + go-live checklist into a single one-page reference
- Recommend user to test the full pipeline with a small `_local` scrape job before scaling to real Italian leads

---
