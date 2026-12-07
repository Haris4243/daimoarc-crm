# Phase 5 Implementation Plan: IMAP Polling, Reply Classification, Notifications

## Overview
Build the inbound email processing pipeline: IMAP polling, bounce/auto-reply detection, reply classification, reply composer UI, and notifications (Telegram + email + daily digest).

---

## Components to Build

### 1. IMAP Poller (`apps/email/imap_poller.py`)
- **Purpose**: Poll `contact@daimoarc.com` via IMAP (IDLE or 2-3 min interval)
- **Key features**:
  - Connect with SSL (port 993) or STARTTLS (port 143)
  - Process only messages related to our campaigns (In-Reply-To/References matching, sender email, fuzzy subject)
  - Leave other mail untouched and unread
  - Never delete mail
  - Configurable poll interval, batch size
  - Graceful error handling, reconnection logic
  - Runs as background task via APScheduler

### 2. Bounce/Auto-reply Detector (`apps/email/bounce_detector.py`)
- **Purpose**: Parse DSN (Delivery Status Notifications) and detect auto-replies
- **Detection rules**:
  - **Hard bounce**: DSN status 5.x.x, `Action: failed`, `Status: 5.0.0` / `5.1.1` (user unknown) / `5.1.2` (domain invalid)
  - **Soft bounce**: DSN status 4.x.x, mailbox full, temporary failure
  - **Auto-reply**: `Auto-Submitted: auto-replied`, `X-Autoreply`, `Precedence: auto_reply`, Italian keywords ("fuori sede", "risposta automatica", "out of office", "assente")
  - **Unsubscribe via reply**: Italian keywords ("cancellami", "non contattatemi", "rimuovete", "stop", "non siamo interessati", "disiscrivimi", "toglietemi")

### 3. Reply Classifier (`apps/email/reply_classifier.py`)
- **Purpose**: Classify human replies into actionable categories
- **Categories**:
  - `interested` - wants to know more, asks for price/meeting/demo
  - `question` - specific question about service, not clearly interested
  - `not_interested` - explicit no, "non ci interessa", "abbiamo già un sito"
  - `out_of_office` - auto-reply with return date (pause + reschedule)
  - `unsubscribe` - explicit opt-out request
  - `other` - unclear, needs human review
- **Approach**: Rule-based first (keywords, patterns), LLM fallback for low-confidence
- **Output**: `classification`, `confidence` (0-100), `suggested_reply_it`, `suggested_reply_en`

### 4. Inbound Processor (`apps/email/inbound_processor.py`)
- **Purpose**: Orchestrate the full inbound flow
- **Flow**:
  1. Fetch new messages from IMAP
  2. Parse headers (Message-ID, In-Reply-To, References, From, Subject, Date)
  3. Match to outbound message (In-Reply-To/References → outbound.message_id, then sender email → contact, then fuzzy subject)
  4. Detect bounce/auto-reply/unsubscribe keywords
  5. If human reply → classify
  6. Store in `inbound_messages` table
  7. Update `outbound_messages` status, stop/pause sequence
  8. Trigger actions: create deal/task, generate suggested reply, send notifications

### 5. Reply Composer Dashboard (`apps/dashboard/templates/inbox/`)
- **Pages**:
  - `/inbox` - thread list with classification badges, unread count
  - `/inbox/{thread_id}` - thread view with Italian/English side-by-side, reply composer
  - Composer: write in English → LLM generates Italian draft → approve/edit → send in-thread (In-Reply-To/References headers)

### 6. Notifications (`apps/notifications/`)
- **Telegram Notifier** (`telegram_notifier.py`):
  - Bot setup: `/start` binds chat_id, store in `settings` table
  - Commands: `/status`, `/pause`, `/resume`, `/stats`, `/digest`
  - Events: interested reply (immediate), any human reply, mockup viewed (batched), approval queue waiting, sequence finished, auto-pause, service down, disk >80%, LLM quota exhausted, daily digest (18:30)
- **Email Alerts** (`email_alerter.py`):
  - Send to `haris1179sultan@gmail.com` via same SMTP
  - Flagged as system alerts (excluded from outreach caps)
- **Daily Digest** (`daily_digest.py`):
  - Runs at 18:30 Europe/Rome
  - Summary: leads added, qualified, queued, sent, replies, bounces, mockup views, LLM usage, caps

---

## Database Models (already exist from Phase 4)
- `InboundMessage` - stores parsed inbound emails
- `OutboundMessage` - updated with reply status
- `SuppressionList` - auto-add on bounce/unsubscribe
- `Campaign`, `SequenceStep`, `EmailVariant` - for sequence control
- `Deal`, `Task` - created on interested reply (Phase 6, but stub now)

---

## Configuration (`.env` additions)
```env
# IMAP
IMAP_HOST=imap.hostinger.com
IMAP_PORT=993
IMAP_USER=contact@daimoarc.com
IMAP_PASSWORD=xxx
IMAP_USE_SSL=true
IMAP_POLL_INTERVAL_SECONDS=180

# Telegram
TELEGRAM_BOT_TOKEN=xxx
TELEGRAM_CHAT_ID=xxx  # Set after /start binding

# Notifications
ALERT_EMAIL=haris1179sultan@gmail.com
DAILY_DIGEST_TIME=18:30
```

---

## Acceptance Criteria (from BRIEF.md §20)
> "simulated replies trigger the right actions and alerts"

**Test scenario**:
1. Send test outbound email (DRY_RUN to haris1179sultan@gmail.com)
2. Simulate inbound reply (via test fixture or fake IMAP)
3. Verify: classified as "interested" → deal created → task created → suggested reply generated → Telegram notification sent → daily digest includes it

---

## Implementation Order
1. **Bounce/Auto-reply Detector** - pure functions, easy to test
2. **Reply Classifier** - rules + LLM, testable with fixtures
3. **IMAP Poller** - integration with fake IMAP server for tests
4. **Inbound Processor** - wires detector + classifier + DB updates
5. **Telegram Notifier** - bot + commands + event dispatch
6. **Email Alerter** - simple SMTP send
7. **Daily Digest** - scheduler job
8. **Reply Composer UI** - dashboard templates + HTMX
9. **Integration Tests** - full cycle with fake IMAP/SMTP

---

## Files to Create/Modify
```
apps/email/
  ├── bounce_detector.py       # NEW
  ├── reply_classifier.py      # NEW
  ├── imap_poller.py           # NEW
  ├── inbound_processor.py     # NEW
  └── __init__.py              # update exports

apps/notifications/
  ├── __init__.py
  ├── telegram_notifier.py     # NEW
  ├── email_alerter.py         # NEW
  ├── daily_digest.py          # NEW
  └── dispatcher.py            # NEW - event → notifiers

apps/dashboard/
  ├── inbox.py                 # NEW - router for inbox pages
  └── templates/inbox/
      ├── index.html           # NEW
      ├── thread.html          # NEW
      └── _reply_form.html     # NEW

tests/
  ├── test_bounce_detector.py  # NEW
  ├── test_reply_classifier.py # NEW
  ├── test_imap_poller.py      # NEW
  └── test_phase5_integration.py # NEW
```

---

## Dependencies to Add
- `aioimaplib` - async IMAP client (or `imaplib` with thread pool)
- `email` - stdlib for parsing
- `python-telegram-bot` - for Telegram bot (or raw HTTP API)