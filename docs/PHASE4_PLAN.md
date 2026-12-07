# Phase 4 Implementation Plan

## Goals
- Email composer with LLM-powered Italian copy
- QA gate before any send
- A/B variants for sequences
- 3-step sequence engine with business-day scheduling
- Sending engine with ramp/caps/windows/auto-pause
- DNS checker (SPF/DKIM/DMARC)
- Unsubscribe endpoint + suppression list enforcement
- Approval Queue / Shadow Mode (first 50 emails)

## Acceptance Criteria
> **In DRY_RUN and with a test send to haris1179sultan@gmail.com, a full 3-step sequence is scheduled correctly and the unsubscribe link works.**

---

## Implementation Steps

### 1. Email Composer (`apps/email/composer.py`)
- [ ] LLM-powered Italian email generation (formal "Lei")
- [ ] Personalization from verified facts only (business name, city, niche, Maps rating/reviews, audit weaknesses)
- [ ] 3 templates per step: introduction, follow_up, final
- [ ] A/B variants for subject, opener, CTA (2-3 variants each)
- [ ] English translation included in output for dashboard review
- [ ] Exactly one content link (mockup URL) + unsubscribe footer link
- [ ] No prices, no exaggerated claims, 80-130 words total

### 2. QA Gate (`apps/email/qa_gate.py`)
- [ ] Language is Italian (basic check)
- [ ] No unresolved placeholders ({...})
- [ ] Length limits: subject ≤60 chars, body 80-130 words
- [ ] Exactly one content link (daimoarc.com subdomain only)
- [ ] Spam trigger word blocklist (editable via settings)
- [ ] No ALL CAPS / excessive exclamation marks
- [ ] Subject not duplicated across same day's sends
- [ ] Recipient not in suppression list
- [ ] Company status still eligible (mockup_approved, not contacted/replied/unsubscribed)
- [ ] Output: pass/fail + detailed report JSON

### 3. Sequence Engine & A/B Variants (`apps/email/sequences.py`)
- [ ] 3-step sequence: day 0, +4 business days, +10 business days
- [ ] Stop on: human reply, bounce, unsubscribe
- [ ] Pause on: out-of-office (resume after return date or default +5 days)
- [ ] A/B variant assignment: random balanced allocation per step
- [ ] Track sends/replies/positive_replies per variant
- [ ] Auto-promote winner only after 100 sends per variant
- [ ] Dashboard shows stats + significance caution

### 4. Sending Engine (`apps/email/sender.py`)
- [ ] SMTP via mailbox host (port 587 STARTTLS or 465 SSL, configurable)
- [ ] One message at a time, random spacing 3-8 minutes
- [ ] Send windows: Mon-Thu 09:00-12:00 & 14:30-17:00 Europe/Rome
- [ ] Skip Italian public holidays, slow down Ferragosto (mid-Aug) & Christmas
- [ ] Warm-up ramp: week 1=10/day, week 2=20, week 3=30, week 4+=40, cap 50/day
- [ ] Hourly cap (configurable, default 20/hr)
- [ ] Auto-pause rules with alert:
  - Hard bounce rate >3% of last 50 sends
  - 3+ hard bounces in one day
  - Repeated SMTP auth/throttling errors (4xx)
  - Account/domain blocked message
- [ ] Resume only on manual click
- [ ] Check suppression list immediately before every send
- [ ] Italian keyword unsubscribe detector (cancellami, non contattatemi, rimuovete, stop, non siamo interessati a ricevere altre email)

### 5. DNS Checker (`apps/email/dns_checker.py`)
- [ ] Verify SPF, DKIM, DMARC for daimoarc.com (DNS lookups only)
- [ ] Print exact records/steps to apply at host
- [ ] Recommend DMARC p=none with reporting to contact@daimoarc.com
- [ ] Warn if SPF/DKIM missing
- [ ] Block automatic sending until DNS check passes (override in settings)
- [ ] Dashboard card showing status

### 6. Unsubscribe Endpoint (`apps/api/routers/unsubscribe.py`)
- [ ] Signed token URL on crm.daimoarc.com/unsubscribe/{token}
- [ ] Token: email + timestamp + HMAC(secret), expires after 30 days
- [ ] Confirmation page in Italian
- [ ] Adds address to suppression_list (permanent, never deleted)
- [ ] Cancels pending messages for that contact
- [ ] Logs event

### 7. Suppression List (`apps/api/models.py` already has table)
- [ ] Enforcement in every send path
- [ ] Italian keyword detector for inbound replies
- [ ] Dashboard: view/search/add/export (no deletion except logged admin action)

### 8. Approval Queue / Shadow Mode (`apps/dashboard/approval_queue.py`)
- [ ] Setting: SHADOW_MODE (default ON), EMAILS_BEFORE_AUTO_SEND=50
- [ ] Queue shows: Italian text, English translation, audit facts, mockup link, QA report
- [ ] Actions: Approve / Edit / Reject (with reason → fed back to prompt notes)
- [ ] After 50 approvals: auto-switch to automatic sending
- [ ] Keep: daily digest with 5 random sent emails for review
- [ ] Global kill switch (pause everything) in dashboard + Telegram command

---

## Files to Create/Modify

### New Files
- `apps/email/__init__.py`
- `apps/email/composer.py` - LLM email composition
- `apps/email/qa_gate.py` - QA validation
- `apps/email/sequences.py` - Sequence engine + A/B variants
- `apps/email/sender.py` - SMTP sending engine
- `apps/email/dns_checker.py` - DNS verification
- `apps/email/unsubscribe.py` - Token generation/validation
- `apps/api/routers/unsubscribe.py` - Unsubscribe endpoint
- `apps/dashboard/approval_queue.py` - Shadow mode approval UI
- `prompts/email_composer.yaml` - Email prompt templates

### Modify
- `apps/api/models.py` - Add OutboundMessage, InboundMessage, EmailVariant, Campaign, SequenceStep, SuppressionList if missing
- `apps/api/database.py` - Ensure all tables created
- `.env.example` - Verify all Phase 4 settings present
- `apps/dashboard/main.py` - Add approval queue routes
- `apps/dashboard/templates/approval_queue/` - Templates

---

## Dependencies
- `aiosmtplib` - async SMTP sending
- `dnspython` - DNS lookups for SPF/DKIM/DMARC
- `itsdangerous` - signed unsubscribe tokens
- `pytz` or `zoneinfo` - timezone handling (Europe/Rome)
- `holidays` - Italian public holidays (or hardcode)

---

## Risk Points
- SMTP sending from Oracle VM (port 25 blocked, must use 587/465)
- Italian holiday calendar maintenance
- A/B variant statistical significance logic
- Race conditions in sequence scheduling
- Token security for unsubscribe links