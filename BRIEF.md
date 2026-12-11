# BRIEF: DaimoArc Lead Generation, Cold Outreach and CRM System

You are building a complete, production-grade, fully automated lead generation + cold email outreach + CRM system for a solo web agency. Read this whole brief before writing code. Work in the phases defined in section 20, and stop at the end of each phase with a summary and the exact commands to test it. Ask me questions only when something truly blocks you; otherwise make sensible decisions, record them in docs/DECISIONS.md, and continue.

--------------------------------------------------------------------
1. BUSINESS CONTEXT
--------------------------------------------------------------------
- Agency: DaimoArc (https://daimoarc.com), run solo by me (Haris) with Claude Code doing the technical work. The company is NOT legally registered yet; do not build any legal/GDPR-logging features beyond what this brief lists.
- Goal: find Italian businesses with no website or a weak website, show them a generated demo mockup of a better site, and email them (in Italian) to sell a new/improved website, with SEO, Google Ads and AI automations as upsells. Whole of Italy, city by city, remote only.
- Niches (v1): home/trade services (plumbers, electricians, painters, locksmiths, gardeners, cleaning, carpenters, HVAC), health/beauty/wellness studios (hairdressers, barbers, beauty centres, nail studios, spas, gyms, yoga/pilates), restaurants/pizzerias/trattorie, local shops, private clinics (dentists, physiotherapists, medical/specialist studios).
- I do NOT speak Italian. All emails, mockup copy and business-facing text must be written in natural Italian; the dashboard and all notifications must be in English, and every Italian email (outbound draft or inbound reply) must show an English translation next to it in the dashboard.
- Outreach channel in v1: email only. Design the code so other channels (WhatsApp, LinkedIn, Instagram DM) can be added later via a channel interface.

--------------------------------------------------------------------
2. HARD CONSTRAINTS
--------------------------------------------------------------------
- ZERO monthly spend. Everything must run on free tiers / open source. If a feature would need money, do the best free alternative and note it in docs/DECISIONS.md.
- Hosting: Oracle Cloud Always Free ARM (aarch64) Ubuntu VM, Milan region. This VM may be shared with another project, so keep the whole system under about 6 GB RAM and be frugal with the disk (storage is scarce): no screenshots stored, no scraped images stored, mockups auto-expire, logs rotate, DB backups are small and rotated.
- Oracle blocks outbound SMTP port 25. All sending goes through the mailbox host's SMTP on port 587 (STARTTLS) or 465 (SSL) and all reading through IMAP (SSL). Make host, ports, user and password configurable in .env. The mailbox contact@daimoarc.com is hosted on Hostinger or Namecheap (I will confirm which); both provide SMTP and IMAP.
- Sender identity is ALWAYS contact@daimoarc.com (display name "Haris | DaimoArc"). No second domain.
- No paid APIs. Runtime LLM calls use free tiers (see section 9).
- All secrets live in .env (never committed), with a committed .env.example.
- You must never send a real email to a business during development. In development and tests, all sends go to a dry-run log or to a local fake SMTP server; the only real test recipient allowed is haris1179sultan@gmail.com.

--------------------------------------------------------------------
3. ARCHITECTURE AND STACK
--------------------------------------------------------------------
Use Python 3.12 for everything. Recommended stack (you may change it with a justification in DECISIONS.md):
- FastAPI + Jinja2 + HTMX + Tailwind (built CSS, no runtime CDN dependency) for the dashboard and public endpoints.
- SQLite in WAL mode via SQLAlchemy 2.x + Alembic migrations (design so a later move to Postgres is easy: no SQLite-only tricks in the models).
- A DB-backed job queue + one scheduler process (APScheduler or equivalent) and separate worker processes, all managed as systemd services. No Redis, no Celery.
- httpx + selectolax/BeautifulSoup for crawling; Playwright (Chromium, headless) only where plain HTTP is not enough, and sparingly because of RAM.
- Caddy as reverse proxy with automatic HTTPS for two subdomains of daimoarc.com: crm.daimoarc.com (dashboard + unsubscribe endpoint) and preview.daimoarc.com (mockups). I will add the DNS A records myself; document it.
- The Maps scraper is the open-source project gosom/google-maps-scraper (https://github.com/gosom/google-maps-scraper), integrated as an external component (Docker or compiled binary, whichever works on ARM64; verify). Read its README/docs yourself to confirm the current flags and output format (CSV/JSON, email extraction from websites, language, geo, depth, concurrency, etc.) and wrap it in a clean adapter module so it can be swapped.

Services (each a module + a systemd unit where needed):
 scraper-runner, enricher, auditor, scorer/filter, validator, llm-gateway, mockup-generator, email-composer (+QA), sender, inbox-poller (IMAP), reply-classifier, notifier (Telegram + email), scheduler, web (dashboard + public endpoints), health-monitor, backup/maintenance.

--------------------------------------------------------------------
4. LEAD LIFECYCLE
--------------------------------------------------------------------
Company-level status (single enum, with status_changed_at and reason):
 new -> enriched -> audited -> qualified -> validated -> mockup_ready -> queued -> contacted -> replied -> interested -> call_scheduled -> proposal_sent -> won / lost
Side states: rejected (with reject_reason), no_email_parked, invalid, bounced, unsubscribed, do_not_contact, nurture, archived.

Lead tiers (decided at qualification):
 - Tier A: has a weak own website AND a validated email (highest priority)
 - Tier B: no website / social-only / booking-platform-only AND a validated email
 - Tier C: qualified business but no email found (parked as no_email_parked for future channels; re-checked on refresh)
The outreach queue always drains Tier A before Tier B. Within a tier, order by fit_score descending, then by review count.

--------------------------------------------------------------------
5. DATA MODEL (create all of this with migrations)
--------------------------------------------------------------------
Use UUIDs or ULIDs as primary keys, created_at/updated_at on every table, soft deletes (is_deleted) rather than hard deletes, snake_case, one value per column, enums for statuses.

companies
 - company_id, business_name, legal_name, vat_number (P.IVA, if found on the site or listing), ateco_code (nullable)
 - dedupe keys: google_place_id (unique), cid/maps_url, domain (normalized, no scheme/www), phone_e164
 - niche, sub_niche, maps_category, size_estimate (solo/micro/small)
 - address, city, province (2-letter), region, postal_code, lat, lng
 - maps_status (operational/closed/temporarily_closed), google_rating, google_review_count, price_level, opening_hours_json (compact)
 - website_url, website_type (none / social_only / booking_platform_only / builder_site / own_site / unreachable), website_status (none/broken/weak/ok/modern)
 - facebook_url, instagram_url, linkedin_url, other_social_json
 - owner_name, owner_name_source, owner_name_confidence
 - is_chain, is_public_body, reject_reason
 - tier (A/B/C), fit_score (0-100), pain_summary (one line, English), weakness_tags (json list)
 - source (google_maps/pagine_gialle/website), source_query, scrape_job_id, scraped_at
 - status, status_changed_at, last_verified_at, next_refresh_at
 - crm_notes (text)

contacts (one row per email/person)
 - contact_id, company_id, first_name, last_name, role (owner/manager/generic), is_primary
 - email, email_type (generic/role/personal/pec/freemail), email_source (website_page/maps/pagine_gialle/other) with the page URL, email_confidence (0-100)
 - validation: syntax_ok, is_disposable, is_role, mx_found, domain_matches_site, verification_status (valid/risky/invalid/unknown), verified_at, bounced (bool), bounce_type (hard/soft), bounced_at
 - phone_e164, is_mobile
 - unsubscribed, unsubscribed_at, do_not_contact, suppression_reason

website_audits (one row per audit; keep only the latest 2 per company)
 - audit_id, company_id, audited_at, reachable, final_url, http_status, https_present (LOG ONLY, zero scoring weight), ttfb_ms, page_weight_kb, request_count (if available)
 - has_viewport_meta, mobile_friendly_guess, responsive_signals, uses_tables_for_layout, uses_flash_or_obsolete_tech
 - cms_detected, cms_version_outdated, builder_detected, copyright_year_found, last_modified_hint
 - has_title, has_meta_description, has_h1, has_contact_form, has_booking_or_ecommerce, has_phone_click_to_call, has_whatsapp_link, has_schema_org, broken_links_sample_count
 - site_quality_score (0-100, higher = better site), weakness_tags (json), audit_notes
 - No screenshots stored. If you want an in-memory render for analysis, discard it immediately.

lead_scores (history)
 - company_id, scored_at, fit_score, components_json (so the dashboard can show why), version of the scoring rules

scrape_jobs and scrape_queue
 - city/niche matrix: city_id, niche, query_text (Italian), status (pending/running/done/failed/blocked), attempts, started_at, finished_at, results_count, new_leads_count, error
cities (seed table)
 - city_id, name, province, region, population, lat, lng, priority_rank (Milan first; then the largest Italian cities/provincial capitals; seed at least the top 100 municipalities, extensible)

campaigns, sequences, sequence_steps, email_variants
 - campaign: name, niche filter, tier filter, language (it), status, daily_cap override
 - sequence_steps: step_number (1..3), delay_business_days (0, 4, 10), prompt_template_ref
 - email_variants: variant_id, step, label (A/B/C), subject_template, opener_style, cta_style, active, sends/replies/positive_replies counters (for stats only)

outbound_messages
 - message_id (our RFC Message-ID), company_id, contact_id, campaign_id, sequence_step, variant_id, status (draft/awaiting_approval/approved/queued/sent/failed/bounced/cancelled)
 - subject_it, body_it, body_en (translation for my review), qa_passed, qa_report_json, llm_provider, llm_model
 - scheduled_for, sent_at, smtp_response, in_reply_to, references_header, mockup_url
inbound_messages
 - inbound_id, message_id, in_reply_to, references_header, from_email, subject, body_text (trimmed), body_en (translation), received_at, matched_company_id, matched_contact_id, is_auto_reply, is_bounce_dsn, classification (interested/question/not_interested/out_of_office/unsubscribe/bounce/other), classification_confidence, handled (bool), suggested_reply_it, suggested_reply_en

suppression_list (permanent, never deleted)
 - email (lowercased), domain (nullable, for domain-level opt-out), reason (unsubscribe/bounce_hard/complaint_words/manual), added_at, source_message_id
 - EVERY send path must check this table immediately before sending, and every lead import must check it.

mockups
 - mockup_id, company_id, slug (random, unguessable), niche_template, generated_at, expires_at (default +30 days), status, html_path (single small file), visit_count, first_visit_at, last_visit_at
mockup_visits
 - mockup_id, visited_at, ip_hash (salted hash, never raw IP), ua_class (mobile/desktop/bot)
 - Ignore known bots/link-scanners when counting visits (user-agent heuristics + a short "first hit within 5 seconds of send" rule).

CRM (end to end)
 - deals: deal_id, company_id, contact_id, stage, value_eur, services_json (website/seo/ads/ai_automation/maintenance), source_campaign_id, opened_at, expected_close_date, closed_at, lost_reason, notes
 - deal_stage_history
 - projects: project_id, deal_id, company_id, name, status (onboarding/in_delivery/review/live/on_hold/cancelled), start_date, due_date, delivered_at, domain_name, hosting_notes, credentials_ref (a pointer/note only, NEVER store passwords)
 - project_milestones: milestone, due_date, done_at, deliverable_link, notes
 - payments: payment_id, project_id/deal_id, kind (deposit/milestone/final/retainer), amount_eur, due_date, paid_at, method, status (pending/paid/overdue), invoice_ref (free text only; the system does NOT generate invoices)
 - retainers: retainer_id, company_id, service, monthly_amount_eur, start_date, renewal_date, status (active/paused/cancelled), next_charge_date, reminders
 - tasks: task_id, related_type/related_id, title, due_at, done_at, auto_generated
 - notes/activity_log: a unified timeline per company (system events + my notes + messages)

system tables
 - settings (key/value with types; all thresholds and caps editable in the dashboard), llm_usage (provider, model, tokens, calls, date), system_events (level, component, message, context), job_runs

Also provide a flat CSV export of company + primary contact + latest status + latest outbound/inbound summary (a view), so data can be imported into any external CRM later.

--------------------------------------------------------------------
6. SCRAPING AND QUALIFICATION
--------------------------------------------------------------------
A. Query generation
 - Build Italian Google Maps queries from niche keyword lists x cities. Include at least: idraulico, elettricista, imbianchino, fabbro, giardiniere, impresa di pulizie, falegname, climatizzazione/condizionatori, parrucchiere, barbiere, centro estetico, estetista, nail, centro benessere/spa, palestra, yoga/pilates, ristorante, pizzeria, trattoria, negozio di abbigliamento (and other shop types as configurable), dentista, studio dentistico, fisioterapista, studio medico, poliambulatorio. Store keywords in a config file so they are editable.
 - Run the matrix city by city (Milan first, then by priority_rank) at night (01:00-05:00 Europe/Rome), throttled. Handle blocks/captchas gracefully: back off, mark the job blocked, retry later, alert me via the notifier. If datacenter IPs get blocked, document a fallback where the scraper runs on my Windows PC (8 GB RAM, no GPU) and ships result files to the server.
B. Ingestion
 - Parse the scraper output, normalize (phone to E.164 with +39, domain lowercase without www, province as 2-letter, strip tracking params), classify website_type (a "website" that is a facebook.com/instagram.com/linktr.ee/wa.me link = social_only; thefork/treatwell/booking-type pages = booking_platform_only; wix/jimdo/google sites/etc. = builder_site; else own_site).
 - Dedupe in this order: google_place_id, then domain, then phone_e164, then fuzzy (name + city). Upsert, never duplicate. Re-scrapes update fields and last-seen timestamps.
C. Reject rules (configurable in settings; store the reject_reason)
 - Not operational per Maps.
 - Chains/franchises: maintained blocklist file (Italian chains per niche) + heuristic (same business name or same domain appearing in 3 or more different cities).
 - Public bodies: categories like comune, scuola pubblica, ASL, ospedale pubblico, ufficio postale, etc., and domains ending .gov.it or containing comune./regione./asl.
 - Already modern site (site_quality_score above threshold) -> rejected as modern_site.
D. Quality thresholds (defaults, all editable)
 - Tier A: google_review_count >= 8 and google_rating >= 3.8 (own_site with weak quality)
 - Tier B: google_review_count >= 8 and google_rating >= 3.8 (no site / social only / booking-platform-only / builder-site)
 - A usable email is REQUIRED to enter the outreach queue; businesses without one become Tier C and are parked.
 - Missing HTTPS is logged but has zero weight in qualification or scoring.
E. fit_score (0-100): weighted components (site weakness, review count and rating as proof of real activity, niche priority, has owner name, email confidence, city priority, has phone/WhatsApp). Store the components so the dashboard can explain every score. Make weights configurable.

--------------------------------------------------------------------
7. ENRICHMENT (email + owner discovery) AND AUDIT
--------------------------------------------------------------------
- For businesses with a website: crawl politely (respect robots.txt, 1-2 req/sec per domain, realistic user agent, timeouts, max ~8 pages): home, contatti/contact, chi siamo/about, privacy/cookie page, footer. Extract emails (including mailto links, obfuscated "[at]" patterns, Cloudflare-protected emails), P.IVA, phone numbers, WhatsApp links, social links, and owner/founder names (heuristics first, LLM extraction from the "chi siamo" text as a fallback, with a confidence value).
- Email ranking and filtering: prefer an address on the business's own domain; allow freemail (gmail, libero, virgilio, etc.) when found on the business's own pages/listing; skip PEC addresses (pec.it, legalmail, etc.; store them as email_type=pec, never email them); skip emails that belong to a third party (web agency, hosting, platform); never invent or guess addresses in v1 (no info@ guessing).
- Directory enrichment: PagineGialle (and similar public Italian directories) as a secondary source for phone/email, scraped slowly and politely; make this a plug-in source module so it can break without affecting the pipeline. Facebook/Instagram: record URLs only; never scrape behind a login or bypass protections.
- Website audit for every lead that has a website (own_site/builder_site): implement the website_audits checks with plain HTTP + HTML analysis (and optionally lightweight Lighthouse-style metrics if it fits the RAM budget). Produce site_quality_score and human-readable weakness_tags such as: not_mobile_friendly, very_slow, outdated_design, no_contact_form, no_booking, no_meta_description, old_copyright_year, outdated_cms, table_layout, builder_template. Also generate a pain_summary in English and a list of 2-3 concrete, verifiable observations in Italian-ready form for personalization (e.g. "il sito non si adatta bene al telefono", "non c'e un modulo di prenotazione", "il sito risponde lentamente"). Only use observations the audit actually verified.

--------------------------------------------------------------------
8. EMAIL VALIDATION (free)
--------------------------------------------------------------------
Pipeline: syntax check -> normalize -> disposable-domain list -> role-address detection -> MX lookup (with caching) -> domain sanity (parked/for-sale/dead domain detection) -> confidence scoring (found on the business's own page = high; directory = medium; freemail = medium) -> verification_status. A direct SMTP RCPT probe is NOT possible from Oracle (port 25 blocked), so do not rely on it. Learn from bounces: parse bounce DSNs from the inbox, mark hard bounces permanently invalid and add them to the suppression list, soft bounces retry up to 2 times.
Only verification_status = valid (or risky above a configurable confidence, default off) can enter the queue.
Refresh: re-verify emails and re-audit sites every 90 days and always before any new outreach; archive leads untouched for 120 days; leads whose full sequence finished with no reply go to nurture, with at most one re-pitch after 120 days.

--------------------------------------------------------------------
9. LLM GATEWAY (free tiers only)
--------------------------------------------------------------------
- Build one provider-agnostic gateway with a fallback chain, configurable in settings: Google Gemini (Flash/Flash-Lite class) -> Groq -> OpenRouter free models -> optional local Ollama model on the ARM VM as a last resort. Model names must NOT be hardcoded (free tiers and model names change often); read them from settings and fail over automatically on 429/5xx/quota errors.
- Per-provider rate limiter (RPM/RPD aware), exponential backoff, daily call budgets, response caching keyed by prompt hash, structured JSON output with schema validation and automatic repair/retry, a llm_usage table, and a dashboard page showing usage and remaining headroom.
- Minimize calls: use deterministic code wherever possible, and one LLM call per lead step wherever possible (e.g. one call returns the Italian email, the English translation and the mockup copy as JSON). Keep prompts as versioned files under prompts/.
- Italian quality matters: prompts must demand natural, polite, professional Italian (formal "Lei" by default, configurable), no machine-translation feel, no exaggerated claims.

--------------------------------------------------------------------
10. DEMO MOCKUP GENERATOR
--------------------------------------------------------------------
- For each lead that is about to enter the queue (generate only for leads scheduled to be contacted within the next ~3 days, to save LLM calls and disk), generate a one-page demo website mockup.
- Implementation: 5 high-quality, modern, responsive, accessible niche templates (trades, beauty/wellness, restaurant, shop, clinic) as static HTML + tiny shared CSS, filled with: business name, city, phone, opening hours, address, Google rating and review count (as shown on Maps), services list and Italian copy (hero headline, short about, services blurbs, call-to-action) generated by the LLM, plus a click-to-call button and a map link. No scraped photos or images (copyright and storage); use CSS-based visuals, icons, gradients and a small bundle of free-license images that you ship in the repo.
- Hosting: files served by Caddy from preview.daimoarc.com/p/<random-slug>, with noindex/nofollow headers, a clear discreet banner "Anteprima dimostrativa creata da DaimoArc", and auto-delete after 30 days (a maintenance job). Each page is a few KB. Log visits to mockup_visits (hashed IP, bot-filtered) and surface "mockup viewed" as a hot-lead signal in the dashboard and in notifications.
- The mockup must clearly look like a genuinely better version of what the business has; tailor the content to the verified weaknesses where sensible.

--------------------------------------------------------------------
11. EMAIL COMPOSITION, QA AND SHADOW MODE
--------------------------------------------------------------------
Content rules for the Italian emails:
 - Short (about 80-130 words), human, plain-text style, no images, no attachments, no tracking pixels, no link shorteners, exactly one content link (the mockup URL), plus the unsubscribe link in the footer.
 - Greeting: "Buongiorno [owner first name/title]" when owner_name confidence is high, otherwise "Buongiorno" + the business name team (e.g. "Buongiorno, team di [Business]"). Never fake familiarity.
 - Personalization from verified facts only: business name, city, niche, a real Maps fact (rating/reviews) and 1-2 verified audit observations or the fact that no website was found. Never invent facts.
 - No prices in the first email or in follow-ups. The CTA is soft: "Le farebbe piacere dare un'occhiata? Se e interessato, risponda a questa email."
 - Sender signature: Haris, DaimoArc, daimoarc.com, contact@daimoarc.com. Footer: a one-line opt-out explanation and the one-click unsubscribe URL.
 - Headers: List-Unsubscribe (mailto + https) and List-Unsubscribe-Post: List-Unsubscribe=One-Click, proper Message-ID on the daimoarc.com domain, correct In-Reply-To/References on follow-ups so they thread properly.
Sequence (3 steps, business days): step 1 at day 0, step 2 at +4, step 3 at +10 (short final "ultimo messaggio" email). Follow-ups add a new angle, are shorter, and never repeat step 1. A sequence stops immediately on any human reply, bounce, or unsubscribe; an out-of-office pauses it and resumes after the stated return date (default +5 days).
A/B variants: at least 2 variants for the subject, opener and CTA of each step, assigned randomly with balanced allocation; track sends/replies/positive replies per variant in the dashboard. Do not auto-promote winners until each variant has at least 100 sends; show the numbers and a simple significance caution.
Automated QA gate before ANY send: language is Italian, no unresolved placeholders, length limits, exactly one content link, link domains allowed (only daimoarc.com subdomains), no spam-trigger words from an editable blocklist, no ALL CAPS/exclamation abuse, subject not duplicated across the same day's sends, recipient not in the suppression list, company status still eligible. Failures go to "needs attention" in the dashboard and never send.
SHADOW MODE (setting, default ON): until 50 emails have been approved by me, every composed email waits in an Approval Queue in the dashboard showing the Italian text, the English translation, the audit facts it relies on, the mockup link and the QA report, with Approve / Edit / Reject (with reason, fed back into the prompt notes). After 50 approvals, switch automatically to automatic sending but keep: a daily digest with 5 random sent emails for review, and a global kill switch (pause everything) in the dashboard and via a Telegram command.

--------------------------------------------------------------------
12. SENDING ENGINE
--------------------------------------------------------------------
- SMTP via the mailbox host (port 587 STARTTLS or 465 SSL, configurable), one message at a time with random spacing of 3-8 minutes, inside send windows Monday-Thursday 09:00-12:00 and 14:30-17:00 Europe/Rome (configurable), skipping Italian public holidays and slowing down around Ferragosto (mid-August) and Christmas.
- Warm-up ramp (daily caps, configurable): week 1: 10/day, week 2: 20, week 3: 30, week 4 and after: 40, absolute cap 50/day. Also respect an hourly/daily limit setting for the host's own sending limits (I will check these, so make them settings).
- Auto-pause rules with an alert: hard-bounce rate above 3% of the last 50 sends, 3 or more hard bounces in one day, repeated SMTP auth/throttling errors (4xx), or any message indicating the account or domain is blocked. Resume only when I click resume.
- Never send to anything in the suppression list; unsubscribe link handling is instant (signed token URL on crm.daimoarc.com, a confirmation page in Italian, adds the address to suppression_list, cancels pending messages, logs an event).
- Also add an "Italian reply keywords" unsubscribe detector (e.g. cancellami, non contattatemi, rimuovete, stop, non siamo interessati a ricevere altre email) that suppresses the address automatically.
- Provide a DNS checker command and dashboard card that verifies SPF, DKIM and DMARC for daimoarc.com (DNS lookups only; you cannot change DNS) and prints the exact records/steps I should apply at my host. Recommend starting DMARC at p=none with reporting to contact@daimoarc.com. Warn clearly if SPF/DKIM are missing and block automatic sending until the DNS check passes (override possible in settings).

--------------------------------------------------------------------
13. INBOX POLLING AND REPLY HANDLING
--------------------------------------------------------------------
- Poll contact@daimoarc.com over IMAP (IDLE if supported, otherwise every 2-3 minutes). Only process messages that relate to our campaigns; leave all other mail untouched and unread (the same mailbox receives website inquiries). Never delete mail.
- Match replies via In-Reply-To/References, then by sender email, then by a fuzzy subject match.
- Detect bounces (DSN parsing) and auto-replies (Auto-Submitted, X-Autoreply, "fuori sede", "risposta automatica" etc.) before any LLM call.
- Classify remaining replies (rules first, LLM second) into: interested, question, not_interested, out_of_office, unsubscribe, other. Store the confidence; low-confidence items are flagged "needs human".
- Actions: any human reply stops the sequence. interested or question -> create/advance a deal to Interested, create a task "reply within 24h", generate an Italian suggested reply plus an English translation, and notify me immediately. not_interested -> mark lost with reason, no more contact. unsubscribe -> suppression. out_of_office -> pause and reschedule.
- I answer interested leads myself: build a reply composer in the dashboard that shows the thread with English translations, lets me write in English with an auto-generated Italian version for approval, and sends in-thread via SMTP.

--------------------------------------------------------------------
14. NOTIFICATIONS
--------------------------------------------------------------------
- Telegram bot (free): the primary real-time channel. Binding flow: I send /start to the bot and the server stores my chat id. Support simple commands: /status, /pause, /resume, /stats, /digest.
- Email alerts to haris1179sultan@gmail.com (sent through the same SMTP, but clearly flagged as system alerts and excluded from the outreach daily cap).
- WhatsApp: build a notifier interface and an OPTIONAL adapter for a free/unofficial WhatsApp gateway, disabled by default and clearly documented as best-effort; do not make anything depend on it.
- Events to notify: interested reply (immediately), any human reply, mockup viewed (batched), approval queue waiting (once per batch), sequence finished, auto-pause triggered, service down or job failures, disk above 80%, LLM quota exhausted, daily digest at 18:30 (leads added, qualified, queued, sent, replies, bounces, mockup views, LLM usage, caps).

--------------------------------------------------------------------
15. CRM AND DASHBOARD (English UI, mobile-friendly)
--------------------------------------------------------------------
Single-user authentication (strong password hash, secure session cookies, CSRF protection, login rate limiting, optional TOTP). Pages:
 1. Overview: funnel (scraped -> qualified -> validated -> queued -> contacted -> replied -> interested -> call -> won), today's sends vs cap, reply rate, bounce rate, pipeline value, revenue this month, alerts.
 2. Leads: fast filterable/sortable table (city, niche, tier, status, score, website_type, has email, tags), bulk actions (reject, requeue, mark do-not-contact), CSV export; lead detail page with the full timeline, audit results, score breakdown, contacts, mockup preview, every message with translations, notes and tasks.
 3. Approval Queue (shadow mode) as described in section 11.
 4. Campaigns and Variants: sequences, per-variant stats, enable/disable.
 5. Inbox: threads with classification, translations, reply composer.
 6. Deals: Kanban by stage (Interested, Call scheduled, Proposal sent, Won, Lost), value, services, automatic reminders (e.g. no activity for 3 days on Interested; proposal sent with no answer after 5 days).
 7. Projects: onboarding checklist, milestones, due dates, payments (pending/paid/overdue with reminders), retainers with renewal reminders 14 and 3 days before renewal, revenue and MRR summaries. No invoice generation (I have no P.IVA yet); just free-text invoice references.
 8. Tasks and Reminders.
 9. Scraping: city x niche matrix with progress and results, a manual "run now" per cell, queue controls.
 10. Suppression List: view/search/add/export (no deletion from the UI except through a deliberate, logged admin action).
 11. System Health: services status, job runs, error log, LLM usage and provider status, DNS check card, sending caps, bounce monitor, disk/RAM, last backup.
 12. Settings: every threshold, cap, window, weight, keyword list, shadow mode toggle, kill switch, provider order, notification toggles. All changes logged.

--------------------------------------------------------------------
16. SCHEDULE (all Europe/Rome)
--------------------------------------------------------------------
- 01:00-05:00 scraping window; enrichment, audit, scoring, validation and mockup generation run continuously at low priority (nice/ionice) outside send windows when possible.
- Composition/QA of the next day's batch in the evening; sending only inside the send windows.
- Inbox poll every 2-3 minutes; digest at 18:30; weekly re-verification/refresh; daily maintenance (expire mockups, rotate logs, prune old audits).
- Nightly SQLite backup via the safe backup API, compressed, 7 daily + 4 weekly copies kept; a restore script and a documented restore test.

--------------------------------------------------------------------
17. SECURITY AND POLITENESS
--------------------------------------------------------------------
- UFW allowing only 22 (key auth only), 80, 443; fail2ban; services run as a non-root user; least privilege on .env and the DB; no secrets in logs; dependency pinning.
- Crawl politely: robots.txt respected for crawling websites, per-domain rate limits, identifiable but ordinary user agent, backoff on errors. Never bypass logins, captchas or access controls beyond what the scraper project itself does.
- Do not store raw IP addresses (hashed only), no personal data beyond what is needed for outreach, and never store payment-card data or passwords anywhere.

--------------------------------------------------------------------
18. DEPLOYMENT STRATEGY (LOCAL FIRST → ORACLE CLOUD)
--------------------------------------------------------------------
**DEPLOYMENT PHASES:**
1. **Local Development & Testing (Months 1-2)** — Run entirely on developer laptop (Windows/macOS/Linux). No Caddy, no systemd, no HTTPS. FastAPI runs directly on `http://localhost:8001` (dashboard) and `http://localhost:8002` (mockups). SQLite at `./data/daimo.db`. Mockups served from `./static/mockups/`. All business logic identical to production.
2. **Oracle Cloud Production (Month 3+)** — Deploy to Oracle Always Free ARM64 VM (Milan) per original spec: Caddy reverse proxy with auto-HTTPS for `crm.daimoarc.com` / `preview.daimoarc.com`, systemd services, UFW/fail2ban hardening, nightly backups.

**KEY DIFFERENCES LOCAL vs CLOUD:**

| Aspect | Local (Dev) | Cloud (Prod) |
|--------|-------------|--------------|
| Reverse Proxy | None (direct FastAPI) | Caddy + auto-HTTPS (Let's Encrypt) |
| Process Manager | Manual / `honcho` / scripts | systemd (4 units: web, jobs, backup, backup.timer) |
| HTTPS | HTTP only (or `mkcert` for local TLS) | Mandatory (Caddy auto) |
| DNS | `localhost` or `/etc/hosts` entries | `crm.daimoarc.com`, `preview.daimoarc.com` A records |
| Database Path | `./data/daimo.db` | `/var/lib/daimo/daimo.db` |
| Mockup Storage | `./static/mockups/` | `/opt/daimo/static/mockups/` (served by Caddy) |
| Backups | Manual script (`scripts/dev_backup.sh`) | systemd timer (daily 03:00, 7 daily + 4 weekly) |
| Hardening | Not needed | UFW, fail2ban, SSH hardening |
| SMTP/IMAP | Mailbox host (587/993) — **same** | Mailbox host (587/993) — **same** |
| Telegram | **Separate test bot** (or notifier disabled) | Production bot (bound chat_id) |
| Base URLs | `BASE_URL=http://localhost:8001`<br>`MOCKUP_BASE_URL=http://localhost:8002` | `BASE_URL=https://crm.daimoarc.com`<br>`MOCKUP_BASE_URL=https://preview.daimoarc.com` |

**DATA CONSISTENCY GUARANTEES:**
- All generated links (mockup URLs, unsubscribe links, email content links) use **configurable `BASE_URL` / `MOCKUP_BASE_URL` settings** (stored in `settings` table + `.env`). No hardcoded domains anywhere.
- Mockup HTML files are **self-contained** (inline CSS, no external assets) — copy `static/mockups/` folder 1:1 during migration.
- Database is **portable SQLite** — `scp data/daimo.db` to cloud, runs unchanged.
- **Never run local + cloud simultaneously** on same mailbox (IMAP conflict) or same Telegram bot (webhook/polling conflict).

**MIGRATION PROCEDURE:** Documented in `docs/LOCAL_TO_CLOUD_MIGRATION.md` (step-by-step, zero data loss).

- Provide an idempotent install/update script (or Makefile), systemd unit files, a Caddyfile for crm.daimoarc.com and preview.daimoarc.com, and docs/SETUP.md listing every manual step I must do, in order: Oracle ingress rules for 80/443, DNS A records for the two subdomains, SPF/DKIM/DMARC records, filling .env (SMTP/IMAP host and credentials, Gemini/Groq/OpenRouter keys, Telegram bot token), binding Telegram, first login, and a first dry run.
- Support a --dry-run / DRY_RUN=1 mode across the whole pipeline (no real sends, writes the would-be emails to the outbox log) and a seed-data command that creates realistic fake leads for UI testing.
- **Local dev scripts:** `scripts/dev_start.sh`, `scripts/dev_stop.sh`, `scripts/dev_backup.sh`, `scripts/dev_restore.sh` for laptop development.

--------------------------------------------------------------------
19. TESTING AND QUALITY BAR
--------------------------------------------------------------------
- Unit tests for: normalization, dedupe, website_type classification, email extraction (including obfuscations), owner-name extraction, scoring/filters, validation, the QA gate, sequence scheduling (business days, holidays, send windows), the ramp/caps logic, suppression enforcement, bounce/auto-reply/unsubscribe detection, reply classification rules.
- An integration test with a local fake SMTP/IMAP server that runs a full cycle: lead -> email queued -> sent -> reply received -> classified -> deal created -> notification emitted.
- Type hints, linting, structured logging with correlation ids, clear error handling (a single failing lead must never stop a batch), idempotent jobs, and a README with an architecture diagram in text form.

--------------------------------------------------------------------
20. PHASES AND ACCEPTANCE CRITERIA
--------------------------------------------------------------------
Phase 0: Read the gosom/google-maps-scraper repo docs, inspect the VM requirements (ARM64 build, Docker vs binary), write docs/PLAN.md and docs/DECISIONS.md, create the repo skeleton, .env.example, DB models and migrations for everything in section 5. STOP and summarize.
Phase 1: Scraper adapter + cities seed + niche keyword config + scrape queue + ingestion with normalization, dedupe, and reject rules; a minimal dashboard (login + Leads table + Scraping page). Acceptance: scrape one niche in Milan and see deduped leads in the dashboard.
Phase 2: Enrichment (site crawl, emails, owner, socials, PagineGialle plug-in), website audit, scoring, tiers. Acceptance: leads show tier, fit score with breakdown, verified weakness tags, and found emails.
Phase 3: Email validation, the LLM gateway with fallbacks and usage tracking, and the mockup generator with hosting and visit tracking. Acceptance: a validated lead gets a live mockup link.
Phase 4: Composer + QA gate + A/B variants + sequences + sending engine with ramp, windows, caps, auto-pause, DNS checker, unsubscribe endpoint and suppression, plus the Approval Queue/shadow mode. Acceptance: in DRY_RUN and with a test send to haris1179sultan@gmail.com, a full 3-step sequence is scheduled correctly and the unsubscribe link works.
Phase 5: IMAP poller, bounce/auto-reply/unsubscribe detection, reply classification, reply composer with translations, Telegram + email notifications, daily digest. Acceptance: simulated replies trigger the right actions and alerts.
Phase 6: Complete CRM: deals Kanban, projects, milestones, payments, retainers, tasks/reminders, overview stats, health page, settings page, CSV export.
Phase 7: Deployment to Oracle, Caddy HTTPS, systemd, backups with restore test, hardening, final docs, and a go-live checklist (shadow mode ON, ramp at week 1).
At the end of every phase: run tests, update docs, commit, and give me a short report with what works, what is stubbed, and what I must do manually.

--------------------------------------------------------------------
21. THINGS YOU MUST NOT DO
--------------------------------------------------------------------
- Do not use or suggest any paid service. Do not send real outreach emails during development. Do not disable shadow mode by default. Do not store screenshots, scraped photos, raw IPs or passwords. Do not guess email addresses. Do not email PEC addresses. Do not claim anything in an email that the audit did not verify. Do not hardcode model names, thresholds or secrets. Do not skip the suppression-list check in any send path.

--------------------------------------------------------------------
22. DEFINITION OF DONE
--------------------------------------------------------------------
From a clean Oracle VM, following docs/SETUP.md, I can: log in to crm.daimoarc.com, see scraped and enriched Italian leads ranked by tier and score, approve my first 50 AI-written Italian emails with English translations and live mockup links, watch the system send and follow up automatically within caps and windows, get Telegram/email alerts when someone replies, answer interested leads from the dashboard, and track the deal through to a won project with milestones, payments and retainers. Everything runs at zero monthly cost.