# Deployment Credentials & Oracle VM Setup Guide

This guide walks you through obtaining all required credentials and setting up the Oracle Cloud Always Free ARM VM before deploying DaimoArc.

---

## Part 1: Email Credentials (SMTP/IMAP)

### Option A: Hostinger (Recommended)
**Why:** Very generous free tier, easy setup, reliable IMAP/SMTP

#### Steps to get email credentials:

1. **Create account on Hostinger**
   - Go to: https://www.hostinger.com/
   - Sign up for free (affordable paid plans after free tier expires)
   - Use the same email as the domain owner: `contact@daimoarc.com`

2. **Add the custom domain**
   - Log in to Hostinger control panel
   - Go to "Domains" → select `daimoarc.com`
   - Choose "DNS Manager" → "Add DNS Record"
   - Add these records (will be used later in Phase 7 for SPF/DKIM/DMARC):
     ```
     Type: A
     Host: crm
     Value: [YOUR_VMS_IP]
     ```

3. **Add a catch-all email address**
   - In Hostinger control panel → "Email Accounts"
   - Click "Create Account"
   - Email: `@daimoarc.com` (catch-all for all daimoarc.com addresses)
   - Password: Generate a strong one (30+ chars, mix of letters/numbers/symbols)
   - Quota: 2 GB (sufficient for testing)

4. **Get SMTP credentials**
   - Go to **"Webmail"** → log in as `contact@daimoarc.com`
   - Open an email to test IMAP access
   - Get these from **"Account Settings" → "POP/IMAP**" (in the webmail client or cPanel):
     ```
     IMAP Host: imap.hostinger.com
     IMAP Port: 993 (SSL)
     IMAP Username: your_hostinger_username
     IMAP Password: [the email account password you just created]

     SMTP Host: smtp.hostinger.com
     SMTP Port: 587 (STARTTLS) or 465 (SSL)
     SMTP Username: your_hostinger_username
     SMTP Password: [the email account password you just created]
     ```
   - **Write these down in your secure notes app.**

5. **Test IMAP access (optional but recommended)**
   - From your local machine (Windows/Mac/Linux):
   ```bash
   # Install IMAP testing tools (if needed)
   # Then run:
   telnet imap.hostinger.com 993

   # Or use telnet to test connection:
   telnet imap.hostinger.com 993
   # You should see: +OK Dovecot ready
   ```

---

### Option B: Namecheap
**For reference only, Hostinger is recommended**

1. Go to https://www.namecheap.com/ → sign up
2. Add domain `daimoarc.com` (or buy domain elsewhere)
3. Get email account at mail.namecheap.com
4. Get IMAP/SMTP credentials from **"MxToolbox"** or directly from control panel (webmail client → Settings)

---

## Part 2: Telegram Bot Setup

### Steps to create Telegram bot and bind it:

1. **Open Telegram** on your phone or desktop
   - Search for the **@BotFather** bot

2. **Create the bot**
   - Click "Start" on BotFather
   - Send: `/newbot`
   - Wait for instructions
   - Answer these questions:
     ```
     Name: DaimoArc Bot
     Username: @DaimoArcBot (make sure it's unique)
     ```
   - **Save the token you receive.** It looks something like:
     ```
     123456789:ABCdefGHIjklMNOpqrsTUVwxyz-xxxx
     ```
   - **Also save the bot username**, for example: `@DaimoArcBot`

3. **Get your Telegram Chat ID**
   - To bind your personal account, you need the `chat_id`:
     - Method A (easiest): Use the native `telebot` or `telegram-send` CLI for quick test:
       ```bash
       python3 -m pip install telegram-send
       telegram-send --token "YOUR_BOT_TOKEN" 'Test message from daimo-arc-crm bot'
       ```
       Check if you receive the message in Telegram; if yes, the bot is working.

     - Method B: Use the official @userinfobot bot (note: bot may not work after Dec 31, 2025)
       - Search for **@userinfobot** on Telegram
       - Instruct it: `start` or `/start`
       - It will reply with your chat id, for example: `123456789`

     - Method C: Use a WebSocket/HTTP API query tool (requires programming):
       ```python
       import requests
       bot_token = "YOUR_BOT_TOKEN"
       chat_id = "YOUR_CHAT_ID"

       # Get basic info about your account
       url = f"https://api.telegram.org/bot{bot_token}/getMe"
       response = requests.get(url).json()
       print("Bot Info:", response)

       # Send test message
       url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
       data = {
           "chat_id": chat_id,
           "text": "DaimoArc Bot is working! ✅"
       }
       requests.post(url, data=data)
       ```

4. **Bind your chat_id to the bot (optional: we'll do this via `/start` command in code)**
   - In Phase 7, after the bot service is running on the VM, you'll send `/start` to the bot from your personal Telegram account
   - The server will parse the update object, extract `from.id` (chat_id), and store it in the DB/Settings
   - **For now, just note your chat id:** `YOUR_CHAT_ID` (for example: `123456789`)

---

## Part 3: LLM API Keys

**You mentioned you already have LLM API keys. If not, here are the go-to free tiers:**

### Google Gemini (Free Tier)
**Credentials:**
1. Go to: https://makersuite.google.com/app/apikey
2. Sign in with your Google account
3. Click "Create API Key"
4. Generate a key (name it: `daimoarc-gemini`)
5. **Save this key** in your safe notes: `GEMINI_API_KEY=<your_generated_key>`

**Model selection (best free tiers):**
- `gemini-flash` — Fast, cheap, good for email composition
- `gemini-flash-1.5` (latest)
- `gemini-flash-1.5-pro` (slightly better quality)

**Cost:** $0.05 per 1M tokens (free tier gives $300 monthly credit)

---

### Groq (Free Tier)
**Credentials:**
1. Go to: https://console.groq.com/keys
2. Sign in / create account
3. Click **"Create API Key"**
4. Generate and copy it: `GROQ_API_KEY=<your_generated_key>`

**Model selection (best free tiers):**
- `llama3-8b-8192` (fast, good quality)
- `llama3-70b-8192` (more powerful, slightly slower)
- `mixtral-8x7b-32768` (excellent, slightly slower but still fast)

**Cost:** Generous free tier (hundreds of requests per month for Llama3-8B)

---

### OpenRouter (Optional fallback)
**Credentials:**
1. Go to: https://openrouter.ai/
2. Sign up → "Pricing" → "Free Models"
3. Choose a free model (for example: **Meta-Llama-3-8B-Instruct** — tends to be free on their free trial)
4. Get API key: click "API Keys" → "Add API Key"
5. **Save it:** `OPENROUTER_API_KEY=<your_key>`

**Note:** OpenRouter free models can be hit-or-miss; keep this as your last resort fallback.

---

### Required Keys for Your `.env` File
You'll need to fill these values in the `.env` file during deployment (`/opt/daimo/.env`):

```env
# Email SMTP/IMAP (from Hostinger)
IMAP_HOST=imap.hostinger.com
IMAP_PORT=993
IMAP_USER=your_hostinger_username
IMAP_PASSWORD=your_email_password_here

SMTP_HOST=smtp.hostinger.com
SMTP_PORT=587
SMTP_USER=your_hostinger_username
SMTP_PASSWORD=your_email_password_here

# Telegram Bot
TELEGRAM_BOT_TOKEN=123456789:ABCdefGHIjklMNOpqrsTUVwxyz
TELEGRAM_CHAT_ID=123456789

# LLM API Keys (at least one must be present)
GEMINI_API_KEY=your_gemma_flash_api_key_here
GROQ_API_KEY=your_groq_key_here
OPENROUTER_API_KEY=your_openrouter_key_here_optional
```

**Note:** Even if you only provide one API key, the LLM Gateway will use your free-tier order (Section 9 in BRIEF.md automation). With two or three, it'll automatically fall back if one quota is exhausted.

---

## Part 4: Oracle Cloud ARM VM Setup

**Goal:** Get an Always Free ARM64 VM in Milan region

---

### Step 1: Create Oracle Cloud Account

#### If you don't have one:
1. Go to: https://www.oracle.com/cloud/free/ (click **"Get Started Free"**)
2. Click the "Create Account" button
3. Fill in all required fields:
   - Name: Haris (or your full name)
   - Email: haris1179sultan@gmail.com (your Gmail address, easier for recovery)
   - Password: Strong password (at least 16 chars, mix of letters/numbers/symbols)
   - Use same credentials on form Step 2
4. Continue through identity verification (they may ask for phone verification)
5. Submit application and wait for approval (usually instant, but can take a few hours)

#### If you already have an account:
- Skip to Step 2.

---

### Step 2: Navigate to Oracle Compute

1. Log in to: https://cloud.oracle.com/
2. In the top menu, click **"Compute"** → **Instances**
3. You'll see the dashboard with instances you have

---

### Step 3: Create a New Compute Instance (Always Free ARM)

#### The "Always Free" ARM instance is in the "Flexible" shape (aarch64)
Click **"Create Instance"**:

1. **Basic Configuration**
   - Shape: Select **"Flexible"** from dropdown (this explicitly shows ARM64 options)
   - Type: **AMD EPYC"** is ARM64 (see icon with "aarch64" in the shape description)
   - Flexible Shape Sidebar:
     - Name: `daimo-vm-arm`
     - Shape Family: **Compute (ARM64)** — look for the "qpu" or `aarch64` icon
     - Specific Shape: **VM.Standard.A1.Flex** (this is the guaranteed Always Free ARM)
     - OCPUs: **1** (required for Always Free)
     - Memory: **2** GB OCPU → **6** GB memory (optionally increase from 6 GB to 10 GB, but ensure you don't exceed the 4 OCPUs/24 GB memory limit)

2. **Networking**
   - VCN: default (Create new VCN or use existing)
   - Subnet (Public): **Create new subnet** (or use existing)
   - Public IP: **Provision a public IP** (this is critical for remote access and DNS A records)
   - Assign a name: `daimo-public-ip`

3. **Boot Configuration**
   - Operating System: **Ubuntu 22.04 LTS with ARM64**
   - Version: **Ubuntu 22.04.0 LTS aarch64** (or latest patch version)
   - SSH Keys: Click "Generate Keys" → this will create an SSH key pair on their side (we'll use password authentication too)
   - Or select **"Use an existing key pair"** if you've generated one previously

4. **Create Instance**
   - Click **"Create"**
   - Wait 2-3 minutes for the instance to boot

---

### Step 4: Get the Instance IP & Details

1. After creation, you'll see the instance in the Instances list
2. Click on your instance to see details
3. **Important Info to Copy:**
   - **Public IP:** This is `WEBSITE_IP` in the guide (for example: `165.22.11.33`)
   - **SSH Username:** `opc` (the OS user Oracle uses by default, we'll change this in hardening)
   - **SSH Commands** (for remote shell access):
     - If you chose "Generate Keys":
       ```
       ssh -i ~/.ssh/oci_openssh_key.pub opc@[your_public_ip]
       ```
     - If you set up password authentication (or for debugging):
       ```
       ssh opc@[your_public_ip]
       # You'll be asked for password: your Oracle account password
       ```
   - **Copy these down** now — you'll need them during Phase 7 deployment.

---

### Step 5: Verify Connectivity (Optional but Recommended)

From your local machine (Windows PowerShell or Linux/Mac terminal):
```bash
# Test SSH connectivity
ssh opc@[your_public_ip]
# You should see Oracle's default Ubuntu login prompt

# To test web access later (after Caddy is set up):
curl -I https://your_public_ip
# Should return HTTP/1.1 404 Not Found (shows the VM is healthy)
```

---

### Step 6: Network Ingress Rules (Oracle Cloud Console)

We'll set this up during Phase 7, but here's what Oracle needs to open:

1. From the Compute → Instances screen
2. Click your instance, then go to **"Network Settings"**
3. Go to **"VNICs"** or **"Network Security Group"**
   - Option A: **Open Network Security Group (NSG) Rules** (Easier)
     - Click **"Edit NSG"**
     - Click **"Create Rule"**
     - **Rule 1 (Allow SSH):**
       - Source CIDR: `0.0.0.0/0` (everything)
       - IP Protocol: `TCP`
       - Source Port: `22`
       - Destination Port: `22`
       - Add Rule
     - **Rule 2 (Allow HTTP):**
       - Source CIDR: `0.0.0.0/0`
       - IP Protocol: `TCP`
       - Source Port: `Any`
       - Destination Port: `80`
       - Add Rule
     - **Rule 3 (Allow HTTPS):**
       - Source CIDR: `0.0.0.0/0`
       - IP Protocol: `TCP`
       - Source Port: `Any`
       - Destination Port: `443`
       - Add Rule

4. Click **"Save Changes"**

**Note:** Later in Phase 7, we'll also add UFW on the VM itself to reinforce this.

---

## Part 5: Summary of All Credentials You Need

### Copy These Values Into Your `.env` Later:

```env
# Domain and DNS
DAIMOARC_DOMAIN=daimoarc.com

# Oracle VM Public IP (get from Console → Compute → Instances)
ORACLE_VM_IP=165.22.11.33  <-- YOU MUST GET THIS

# Email (SMTP/IMAP) - from Hostinger
IMAP_HOST=imap.hostinger.com
IMAP_PORT=993
IMAP_USER=your_hostinger_username
IMAP_PASSWORD=your_email_account_password

SMTP_HOST=smtp.hostinger.com
SMTP_PORT=587
SMTP_USER=your_hostinger_username
SMTP_PASSWORD=your_email_account_password

# Telegram Bot
TELEGRAM_BOT_TOKEN=123456789:ABCdefGHIjklMNOpqrsTUVwxyz
TELEGRAM_CHAT_ID=123456789  <-- YOU MUST GET THIS

# LLM API Keys
GEMINI_API_KEY=your_Google_API_key_here
GROQ_API_KEY=your_Groq_API_key_here
OPENROUTER_API_KEY=your_OpenRouter_API_key_here

# Alerts
ALERT_EMAIL=haris1179sultan@gmail.com
DAILY_DIGEST_TIME=18:30
```

---

## Part 6: Testing Checklist

Before we start Phase 7 scripts, verify you can complete these:

- [ ] **Email account created** at Hostinger (or Namecheap)
- [ ] **SMTP/IMAP credentials** copied and saved securely
- [ ] **Telegram bot created** with token saved
- [ ] **Telegram chat id** obtained (via test message or bot)
- [ ] **Google / Gemini API key** generated (or whichever LLM provider you're using)
- [ ] **Oracle ARM VM** created and IP address obtained
- [ ] **SSH connectivity** works from your local machine
- [ ] **Network Ingress rules** configured in Oracle Cloud console (for 22/80/443)
- [ ] **Domain `daimoarc.com`** is registered and you can access DNS management
- [ ] **Plan to create DNS A records**:
  - A `crm.daimoarc.com` → `$ORACLE_VM_IP`
  - A `preview.daimoarc.com` → `$ORACLE_VM_IP`

---

## Part 7: When You're Ready for Phase 7

Once you've completed the checklist above, you should possess:

1. All `.env` values listed above
2. The Oracle VM public IP (assign `ORACLE_VM_IP` variable)
3. The Telegram chat_id

**Schedule:** Set aside 1-2 hours to run through these credential and Oracle VM steps.

**Questions?** Write them down; we'll tackle them before moving to Phase 7 script implementation.

---

## Reference Links

| Resource | URL |
|----------|-----|
| Hostinger | https://www.hostinger.com/ |
| Hostinger cPanel / Webmail | Hostinger control panel (log in → Webmail) |
| Telegram BotFather | https://t.me/botfather |
| Google Gemini API Cloud Console | https://makersuite.google.com/app/apikey |
| Groq API Keys | https://console.groq.com/keys |
| Oracle Cloud Free Tier | https://www.oracle.com/cloud/free/ |
| Oracle Compute Instances | https://cloud.oracle.com/compute/instances |
| Oracle ARM Shapes (Always Free) | VM.Standard.A1.Flex - AMD EPYC (aarch64) |

---

## Quick Start Timeline (approximate)

| Time | Action |
|------|--------|
| **0-30 minutes** | Create Hostinger email account, get SMTP credentials |
| **30-60 minutes** | Create Telegram bot, send `/start` to get chat_id |
| **60-90 minutes** | Generate LLM API keys (Gemini + Groq) |
| **90-120 minutes** | Create Oracle Cloud account if not exists, create ARM VM |
| **120-150 minutes** | Test SSH connectivity to VM |
| **150-180 minutes** | Configure Network Ingress rules in Oracle Cloud |
| **180+ minutes** | All credentials gathered — we can start Phase 7 scripts |

---

## Important Notes

1. **Changes in Phase 7:** When we implement the deployment scripts, we'll use these credentials to configure the VM automatically. The `scripts/install_daimo.sh` script will set up the user, Python environment, system packages, and services.
2. **.env file security:** The `.env` file contains sensitive information (passwords, API keys). We will:
   - Never commit `.env` to git (already in `.gitignore`)
   - Set strict permissions on it during deployment: `chmod 600 /opt/daimo/.env`
   - Document how to regenerate credentials if compromised
3. **Oracle Free Tier Limits:**
   - 4 OCPUs max (we use 1)
   - 24 GB memory max (we use 6 GB with option to stretch to 10 GB)
   - 200 GB block volume free (not needed, we'll use ephemeral disk)
   - 10 TB egress bandwidth per month (plenty)
4. **Payment:** The Just-in-Time billing cap ($300/mo) is generous; with 4 OCPUs, you're staying within Always Free limits. You will not be charged anything beyond the free tier as long as you stay under the limits.

---

## Next Article in This Guide

Once you have your credentials and Oracle VM IP ready, we'll proceed to **Phase 7 Implementation** where we create:
- System hardening script
- Installation script for the DaimoArc app
- systemd service files
- Caddy reverse proxy configuration (HTTPS)
- Backup & restore scripts
- Complete `docs/SETUP.md` with step-by-step instructions

**Just let me know when you have your credentials and Oracle VM ready!** 🚀
