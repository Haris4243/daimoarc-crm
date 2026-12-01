# Phase 3 Implementation Plan

## Goals
- Email validation pipeline with confidence scoring
- LLM gateway with fallback chain and usage tracking
- Mockup generator with LLM-powered Italian copy
- Verified leads get live mockup links

## Acceptance Criteria
> **A validated lead gets a live mockup link.**

## Implementation Steps

### 1. Email Validation Pipeline (`apps/validator/`)
- [ ] Email syntax validation (using email-validator)
- [ ] Disposable domain detection (blocklist)
- [ ] Role address detection
- [ ] MX lookup with caching
- [ ] Domain sanity checks (parked/for-sale detection)
- [ ] Confidence scoring (0-100)
- [ ] Bounce parsing from DSN
- [ ] Update `verification_status` field

### 2. LLM Gateway (`apps/llm/`)
- [ ] Provider-agnostic gateway class
- [ ] Fallback chain: Gemini → Groq → OpenRouter → Ollama
- [ ] Rate limiting per provider
- [ ] Response caching by prompt hash
- [ ] JSON schema validation
- [ ] Usage tracking in `llm_usage` table
- [ ] Prompt templates in `prompts/` directory

### 3. Mockup Generator Enhancement
- [ ] LLM integration for Italian copy generation
- [ ] 5 niche templates (trades, beauty, restaurant, shop, clinic)
- [ ] Host-ready file output
- [ ] Visit tracking
- [ ] Link to validated lead

### 4. Dashboard Integration
- [ ] Validated leads view
- [ ] Mockup management UI
- [ ] Mockup preview page

### 5. Tests
- [ ] Unit tests for email validation
- [ ] Integration test for validate → mockup flow

## Files to Create/Modify
**New files:**
- `apps/validator/__init__.py` - Email validation pipeline
- `apps/validator/email_validator.py` - Core validation logic
- `apps/llm/__init__.py` - LLM gateway
- `apps/llm/gateway.py` - Provider management
- `apps/llm/cache.py` - Response caching
- `apps/llm/schemas.py` - JSON schemas
- `prompts/mockup_copy.yaml` - Prompt templates

**Modify:**
- Update `.env.example` with LLM keys
- Add dashboard routes for mockups

## Dependencies Added
- `httpx` (already in requirements.txt) - for HTTP calls to LLM APIs
- `email-validator` (already in requirements.txt)
- Add: `tldextract` for domain analysis
- Add: `cachetools` for in-memory caching

## Risk Points
- Mockup generation requires LLM API calls
- Need to handle rate limits gracefully
- Email validation without SMTP RCPT probe (port 25 blocked)