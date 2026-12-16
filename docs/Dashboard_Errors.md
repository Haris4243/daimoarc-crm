# Dashboard Errors & Fixes Reference

## Template Context Requirements

**Pages extending `dashboard.html` must provide:**
- `stats` dict: `total_leads`, `tier_a`, `tier_b`
- `user` dict: `name`, `email`, `initials` (via `get_user_context(user)`)

**Helper**: `get_user_context(user)` in `apps/dashboard/auth.py`

---

## Fixed Issues

### 1. Settings Page 500 - Missing `stats` & `user` context
**Fix**: Added `stats` calculation (Company counts by tier) and `get_user_context(current_user)` in `settings_page()`

### 2. Health Page 500 - Missing `stats` & wrong `user` format
**Fix**: Added `stats` and changed `user` to `get_user_context(current_user)` in `health_dashboard()`

### 3. Scraping Page - Hardcoded user dict
**Fix**: Replaced hardcoded dict with `get_user_context(current_user)` in `scraping_matrix()`

### 4. Overview Page - Manual user dict construction
**Fix**: Use `get_user_context(current_user)` in `overview_dashboard()`

### 5. Start-All Button 500 - Missing `current_user` in call
**Fix**: Pass `current_user=current_user` when calling `scraping_matrix()` from `start_all_pending()`

### 6. Scraping Page Enum Error - Stale `SubNiche` values in DB
**Error**: `LookupError: 'idraulico' not in NicheCategory`
**Fix**: Filter queries with `.where(ScrapeJob.niche.in_(valid_niche_values))` where `valid_niche_values = [n.value for n in NicheCategory]`

### 7. Start-All HTMX Message/Table Issue
**Error**: Action message outside `#scraping-matrix` HTMX target, causing table removal
**Fix**: Moved action message inside `#scraping-matrix`; created partial template `_matrix.html`

### 8. HTMX Page Duplication on Button Clicks
**Error**: Full page returned for HTMX requests, swapped into `#scraping-matrix` causing duplication
**Fix**: Detect `HX-Target` header to distinguish navigation (hx-boost, no target) from button clicks (has target):
```python
is_htmx_targeted = request.headers.get("HX-Target") is not None
# Return partial for buttons, full page for navigation
```

### 9. Start-All Message Not Displaying
**Error**: `hx-on::after-request` on Start-All button removed its own response message
**Fix**: Remove `hx-on::after-request` from Start-All; keep only on Refresh button

---

## Key Patterns

**HTMX Navigation (hx-boost)**: No `HX-Target` header → return full page
**HTMX Buttons**: Have `HX-Target` header → return partial template

**Action Message Handling**:
- Full page: Show in template when `action_result` param present
- HTMX: Include in partial template `_matrix.html`
- Clear on Refresh: `hx-on::after-request` on Refresh button only