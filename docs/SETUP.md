# DaimoArc CRM — Oracle Cloud Production Setup Guide

**Follow this guide step-by-step on a fresh Oracle Cloud Always Free ARM64 VM (Ubuntu 22.04, Milan region).**

---

## Prerequisites (Before You Start)

- [ ] Oracle Cloud account with Always Free ARM64 VM provisioned
- [ ] VM public IP address noted
- [ ] DNS provider access (to create A records)
- [ ] Mailbox credentials (SMTP/IMAP for contact@daimoarc.com)
- [ ] LLM API keys (Gemini, Groq, OpenRouter)
- [ ] Telegram bot created (get token from @BotFather)
- [ ] SSH key pair for VM access

---

## Step 1: Oracle Cloud Console — Ingress Rules

1. Open Oracle Cloud Console → **Networking → Virtual Cloud Networks → [your VCN] → Security Lists**
2. Edit the default security list (or create new one)
3. Add **Ingress Rules**:
   - **Rule 1:** Source `0.0.0.0/0`, Protocol `TCP`, Destination Port `80` (HTTP)
   - **Rule 2:** Source `0.0.0.0/0`, Protocol `TCP`, Destination Port `443` (HTTPS)
   - **Rule 3:** Source `YOUR_IP/32`, Protocol `TCP`, Destination Port `22` (SSH — restrict to your IP!)
4. Save changes

---

## Step 2: DNS Configuration

At your DNS provider, create two **A records** pointing to the VM public IP:

| Record | Type | Value |
|--------|------|-------|
| `crm` | A | `<VM_PUBLIC_IP>` |
| `preview` | A | `<VM_PUBLIC_IP>` |

**Also configure email DNS for `daimoarc.com`:**

| Record | Type | Value |
|--------|------|-------|
| `@` | TXT (SPF) | `v=spf1 include:_spf.hostinger.com ~all` |
| `default._domainkey` | TXT (DKIM) | `v=DKIM1; k=rsa; p=<GET_FROM_HOSTINGER>` |
| `_dmarc` | TXT (DMARC) | `v=DMARC1; p=none; rua=mailto:contact@daimoarc.com; ruf=mailto:contact@daimoarc.com` |

> **Note:** Get DKIM public key from Hostinger/Namecheap mailbox settings. Start DMARC at `p=none`, migrate to `p=quarantine` → `p=reject` after monitoring.

---

## Step 3: Initial VM Access & Hardening

```bash
# SSH into VM (replace with your VM IP)
ssh ubuntu@<VM_PUBLIC_IP>

# Switch to root
sudo -i

# Run hardening script (from the repo — but first we need the repo!)
# For now, run the commands manually or clone repo first:
apt update && apt upgrade -y
apt install -y git

# Clone repo as ubuntu user (we'll move it to /opt/daimo after)
cd /home/ubuntu
git clone https://github.com/Haris4243/daimoarc-crm.git daimoarc-crm
```

---

## Step 4: Run Hardening Script

```bash
# As root
cd /home/ubuntu/daimoarc-crm
bash scripts/hardening.sh

# This will:
# - Update system & install ufw, fail2ban, caddy, python3.12-venv
# - Configure UFW (allow 22, 80, 443)
# - Harden SSH (key-only, no root, no password)
# - Configure fail2ban for SSH + Caddy
# - Create daimo user
# - Set up directories & permissions
# - Configure kernel hardening
# - Enable unattended security upgrades
```

**After hardening:**
- Add your SSH public key to `/home/daimo/.ssh/authorized_keys`
- Test SSH as `daimo` user: `ssh daimo@<VM_IP>`

---

## Step 5: Move Repo & Install Application

```bash
# As root
mv /home/ubuntu/daimoarc-crm /opt/daimo
chown -R daimo:daimo /opt/daimo

# As daimo user
sudo -u daimo -i
cd /opt/daimo
bash scripts/install_daimo.sh
```

**This creates:**
- Python venv at `/opt/daimo/venv`
- Installs all Python dependencies
- Creates `.env` from `.env.example` (YOU MUST EDIT IT)
- Runs database migrations
- Initializes database with seed data

---

## Step 6: Configure `.env` with Real Credentials

```bash
# As daimo user
cd /opt/daimo
vim .env
```

**Required fields to fill:**

```env
# Mailbox (SMTP + IMAP)
SMTP_HOST=smtp.hostinger.com
SMTP_PORT=587
SMTP_USER=contact@daimoarc.com
SMTP_PASSWORD=<your_smtp_password>
SMTP_FROM="Haris | DaimoArc <contact@daimoarc.com>"
SMTP_USE_TLS=true

IMAP_HOST=imap.hostinger.com
IMAP_PORT=993
IMAP_USER=contact@daimoarc.com
IMAP_PASSWORD=<your_imap_password>

# LLM API Keys (at least one required)
GEMINI_API_KEY=<your_gemini_key>
GEMINI_MODEL=gemini-3.5-flash
GROQ_API_KEY=<your_groq_key>
GROQ_MODEL=openai/gpt-oss-20b
OPENROUTER_API_KEY=<your_openrouter_key>

# Telegram (PRODUCTION bot - different from local test bot!)
TELEGRAM_BOT_TOKEN=<production_bot_token_from_botfather>
TELEGRAM_CHAT_ID=<your_chat_id_after_binding>

# Production URLs
BASE_URL=https://crm.daimoarc.com
MOCKUP_BASE_URL=https://preview.daimoarc.com

# Security
UNSUBSCRIBE_TOKEN_SECRET=<generate_random_32_char_string>

# Keep these for production
DRY_RUN=false
DEBUG=false
LOG_LEVEL=INFO
```

> **Generate a secure secret:** `openssl rand -hex 32`

---

## Step 7: Install Systemd Services

```bash
# As root
cp /opt/daimo/scripts/daimo-web.service /etc/systemd/system/
cp /opt/daimo/scripts/daimo-jobs.service /etc/systemd/system/
cp /opt/daimo/scripts/daimo-backup.service /etc/systemd/system/
cp /opt/daimo/scripts/daimo-backup.timer /etc/systemd/system/

systemctl daemon-reload
```

---

## Step 8: Configure Caddy

```bash
# As root
cp /opt/daimo/docs/Caddyfile /etc/caddy/Caddyfile
systemctl reload caddy
```

**Wait 30-60 seconds** for Caddy to provision Let's Encrypt certificates.

---

## Step 9: Start Services

```bash
# As root
systemctl enable --now daimo-web daimo-jobs daimo-backup.timer

# Check status
systemctl status daimo-web daimo-jobs caddy
```

---

## Step 10: Bind Telegram Bot

1. Open Telegram, search for your bot (@your_bot_name)
2. Send `/start`
3. Check dashboard Settings page → Telegram section should show "Bound: Yes" with your chat_id
4. Test: send `/status` to bot, should get a response

---

## Step 11: Go-Live Checklist

Verify each item:

| Check | How to Verify |
|-------|---------------|
| Dashboard loads | Visit `https://crm.daimoarc.com` — login page appears |
| HTTPS works | Lock icon in browser, cert valid |
| Mockup preview | Generate a test mockup (enrichment endpoint), visit `https://preview.daimoarc.com/p/<slug>` |
| Sunsetting banner | Mockup page shows "Anteprima dimostrativa creata da DaimoArc" |
| Login works | Login with admin credentials |
| Shadow mode ON | Settings page → Shadow Mode = ON |
| Test email (DRY_RUN) | Use dashboard to send test email to `haris1179sultan@gmail.com` |
| Mockup links in emails | Check test email — mockup URL uses `https://preview.daimoarc.com/p/...` |
| Unsubscribe links | Check test email — unsubscribe URL uses `https://crm.daimoarc.com/unsubscribe/...` |
| Telegram `/status` | Responds with system status |
| Backup timer active | `systemctl list-timers | grep daimo` shows next run |
| Disk/RAM OK | `df -h`, `free -h` show healthy usage |

---

## Step 12: First Real Test (After Checklist Passes)

1. **Disable DRY_RUN:** Edit `.env` → `DRY_RUN=false`, restart `daimo-web` and `daimo-jobs`
2. **Run a small scrape:** Use Scraping page → pick one city + niche → "Run Now"
3. **Watch enrichment:** Leads should progress through enriched → audited → qualified → validated
4. **Approve first 50 emails:** Shadow mode requires manual approval — use Approval Queue
5. **Monitor:** Telegram alerts for interested replies, daily digest at 18:30

---

## Rollback / Recovery

**If something breaks:**

```bash
# Stop services
systemctl stop daimo-web daimo-jobs

# Restore from backup (list backups first)
ls -la /opt/daimo/backups/
# Restore DB
cp /opt/daimo/backups/daimo_YYYYMMDD_HHMMSS.db /var/lib/daimo/daimo.db

# Restart
systemctl start daimo-web daimo-jobs
```

**Full VM recreation:** Re-run from Step 3 — the repo and this guide are the source of truth.

---

## Ongoing Maintenance

| Frequency | Task |
|-----------|------|
| Daily | Check Telegram digest, monitor backup logs |
| Weekly | `systemctl status daimo-*`, `df -h`, `free -h` |
| Monthly | `apt update && apt upgrade -y` (security patches) |
| Quarterly | Review Google Maps scraper binary, update if needed |

---

## Key Files Reference

| File | Purpose |
|------|---------|
| `/opt/daimo/.env` | All runtime configuration (secrets!) |
| `/opt/daimo/data/daimo.db` | SQLite database (WAL mode) |
| `/opt/daimo/static/mockups/` | Generated mockup HTML files |
| `/opt/daimo/backups/` | Daily DB + logs backups (7 daily kept) |
| `/var/log/caddy/` | Caddy access/error logs |
| `/var/log/syslog` | System logs (fail2ban, systemd) |
| `journalctl -u daimo-web -f` | Live web service logs |
| `journalctl -u daimo-jobs -f` | Live scheduler logs |

---

## Troubleshooting

| Issue | Solution |
|-------|----------|
| Caddy certs not issuing | Check DNS A records resolve to VM IP; check port 80/443 open in Oracle ingress |
| Services won't start | `journalctl -u daimo-web -n 50` for errors; check `.env` syntax |
| IMAP not polling | Verify IMAP credentials in `.env`; check `journalctl -u daimo-jobs` |
| Emails not sending | Check SMTP credentials; verify sending window (Europe/Rome time); check `DRY_RUN=false` |
| High disk usage | `df -h`; clean old backups in `/opt/daimo/backups/`; check log rotation |
| Telegram not working | Verify bot token; send `/start` again; check `TELEGRAM_CHAT_ID` in settings |

---

## Support

- Check `docs/LOCAL_TO_CLOUD_MIGRATION.md` for migration from local dev
- Check `docs/PHASE7_PLAN.md` for implementation details
- Telegram `/status` for quick health check
- Dashboard `/health` page for detailed system status