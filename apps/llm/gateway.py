"""LLM Gateway with fallback chain and rate limiting."""
import asyncio
import json
import logging
import os
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional, Dict, Any, List, Callable, Awaitable

import httpx
from pydantic import ValidationError

from .cache import LLMResponseCache
from .schemas import SchemaValidator, MockupCopySchema, EmailSubjectSchema
from .prompts import get_prompt, get_prompt_hash

logger = logging.getLogger(__name__)

# Default configuration
DEFAULT_PROVIDER_ORDER = ["gemini", "groq", "openrouter"]
DEFAULT_MAX_TOKENS_PER_DAY = 50000
DEFAULT_MAX_TOKENS_PER_CALL = 4096


@dataclass
class LLMRequest:
    """Request to LLM gateway."""
    prompt: str
    schema_name: Optional[str] = None
    temperature: float = 0.7
    max_tokens: Optional[int] = None
    provider: Optional[str] = None  # If None, use fallback chain


@dataclass
class LLMResponse:
    """Response from LLM gateway."""
    content: str
    provider: str
    model: str
    tokens_used: int
    cached: bool = False
    error: Optional[str] = None


@dataclass
class ProviderConfig:
    """Configuration for an LLM provider."""
    name: str
    api_key: str
    base_url: str
    model: str
    rate_limit_rpm: int = 60  # Requests per minute
    rate_limit_rpd: int = 1000  # Requests per day
    max_tokens_per_day: int = 100000


class RateLimiter:
    """Simple in-memory rate limiter."""

    def __init__(self, max_requests: int, window_seconds: int):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._requests: List[float] = []

    def is_allowed(self) -> bool:
        """Check if request is allowed under rate limit."""
        now = time.time()
        # Remove old requests outside the window
        self._requests = [t for t in self._requests if now - t < self.window_seconds]

        if len(self._requests) >= self.max_requests:
            return False

        self._requests.append(now)
        return True

    def remaining(self) -> int:
        """Get remaining requests in current window."""
        now = time.time()
        self._requests = [t for t in self._requests if now - t < self.window_seconds]
        return max(0, self.max_requests - len(self._requests))


class LLMGateway:
    """LLM gateway with provider fallback, rate limiting, and caching."""

    def __init__(
        self,
        providers: Optional[List[ProviderConfig]] = None,
        cache: Optional[LLMResponseCache] = None,
        daily_budget_tokens: int = DEFAULT_MAX_TOKENS_PER_DAY,
        max_tokens_per_call: int = DEFAULT_MAX_TOKENS_PER_CALL,
        allow_insecure: bool = False,
        auto_configure: bool = True
    ):
        self.providers: Dict[str, ProviderConfig] = {}
        self.rate_limiters: Dict[str, RateLimiter] = {}
        self.daily_token_usage: Dict[str, int] = {}
        self.cache = cache or LLMResponseCache()
        self.daily_budget_tokens = daily_budget_tokens
        self.max_tokens_per_call = max_tokens_per_call
        self.allow_insecure = allow_insecure
        self._http_client: Optional[httpx.AsyncClient] = None
        self._initialized = False

        # Add providers if provided
        for provider in providers or []:
            self.add_provider(provider)

        # Auto-configure providers from environment variables
        if auto_configure:
            self._auto_configure_providers()

    def _auto_configure_providers(self):
        """Auto-configure providers from environment variables."""
        # Gemini - use working model as default (gemini-3.5-flash works, gemini-2.0-flash 404s)
        if os.getenv("GEMINI_API_KEY"):
            self.add_provider(ProviderConfig(
                name="gemini",
                api_key=os.getenv("GEMINI_API_KEY"),
                base_url="https://generativelanguage.googleapis.com/v1beta/models",
                model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash")
            ))

        # Groq - use working model as default (llama3-8b-8192-fast-live decommissioned, openai/gpt-oss-20b works)
        if os.getenv("GROQ_API_KEY"):
            self.add_provider(ProviderConfig(
                name="groq",
                api_key=os.getenv("GROQ_API_KEY"),
                base_url="https://api.groq.com/openai/v1",
                model=os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
            ))

        # OpenRouter
        if os.getenv("OPENROUTER_API_KEY"):
            self.add_provider(ProviderConfig(
                name="openrouter",
                api_key=os.getenv("OPENROUTER_API_KEY"),
                base_url="https://openrouter.ai/api/v1",
                model=os.getenv("OPENROUTER_MODEL", "gpt-4o-mini")
            ))

    def add_provider(self, provider: ProviderConfig):
        """Add or update a provider configuration."""
        self.providers[provider.name] = provider
        self.rate_limiters[provider.name] = RateLimiter(
            provider.rate_limit_rpm,
            60  # 1 minute window for RPM
        )
        self.daily_token_usage[provider.name] = 0

    def _init_http_client(self):
        """Initialize HTTP client with secure settings."""
        if self._http_client is None:
            self._http_client = httpx.AsyncClient(
                timeout=30.0,
                verify=not self.allow_insecure
            )
        self._initialized = True

    def get_provider_order(self) -> List[str]:
        """Get provider order from environment or default."""
        order = os.getenv("LLM_PROVIDER_ORDER", "")
        if order:
            return [p.strip() for p in order.split(",") if p.strip()]

        env_order = [
            os.getenv("LLM_PRIMARY", "").strip(),
            os.getenv("LLM_FALLBACK", "").strip(),
            os.getenv("LLM_LAST_RESORT", "").strip()
        ]
        return [p for p in env_order if p]

    async def _call_gemini(self, request: LLMRequest) -> LLMResponse:
        """Call Gemini API via REST."""
        import httpx

        provider = self.providers.get("gemini")
        if not provider:
            raise ValueError("Gemini provider not configured")

        url = f"{provider.base_url}/{provider.model}:generateContent?key={provider.api_key}"
        payload = {
            "contents": [{"parts": [{"text": request.prompt}]}],
            "generationConfig": {
                "temperature": request.temperature,
                "maxOutputTokens": request.max_tokens or self.max_tokens_per_call
            }
        }

        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(url, json=payload)
            response.raise_for_status()
            data = response.json()

        candidates = data.get("candidates", [])
        if candidates:
            content = candidates[0].get("content", {})
            parts = content.get("parts", [])
            text = "".join(p.get("text", "") for p in parts)
            usage = data.get("usageMetadata", {})
            tokens = usage.get("totalTokenCount", len(text.split()))

            return LLMResponse(
                content=text,
                provider="gemini",
                model=provider.model,
                tokens_used=tokens
            )

        raise ValueError("Invalid Gemini response: no candidates")

    async def _call_groq(self, request: LLMRequest) -> LLMResponse:
        """Call Groq API."""
        provider = self.providers.get("groq")
        if not provider:
            raise ValueError("Groq provider not configured")

        headers = {
            "Authorization": f"Bearer {provider.api_key}",
            "Content-Type": "application/json"
        }

        payload = {
            "model": provider.model,
            "messages": [{"role": "user", "content": request.prompt}],
            "temperature": request.temperature,
            "max_tokens": request.max_tokens or self.max_tokens_per_call
        }

        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                f"{provider.base_url}/chat/completions",
                headers=headers,
                json=payload
            )
            response.raise_for_status()
            data = response.json()

        choices = data.get("choices", [])
        if choices:
            message = choices[0].get("message", {})
            content = message.get("content", "")
            # Some models (e.g., reasoning models) put content in reasoning field
            if not content and message.get("reasoning"):
                content = message.get("reasoning", "")
            usage = data.get("usage", {})
            tokens = usage.get("total_tokens", len(content.split()))

            return LLMResponse(
                content=content,
                provider="groq",
                model=provider.model,
                tokens_used=tokens
            )

        raise ValueError("Invalid Groq response")

    async def _call_openrouter(self, request: LLMRequest) -> LLMResponse:
        """Call OpenRouter API."""
        provider = self.providers.get("openrouter")
        if not provider:
            raise ValueError("OpenRouter provider not configured")

        headers = {
            "Authorization": f"Bearer {provider.api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://daimoarc.com",
            "X-Title": "DaimoArc CRM"
        }

        payload = {
            "model": provider.model,
            "messages": [{"role": "user", "content": request.prompt}],
            "temperature": request.temperature,
            "max_tokens": request.max_tokens or self.max_tokens_per_call
        }

        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                f"{provider.base_url}/chat/completions",
                headers=headers,
                json=payload
            )
            response.raise_for_status()
            data = response.json()

        choices = data.get("choices", [])
        if choices:
            message = choices[0].get("message", {})
            content = message.get("content", "")
            usage = data.get("usage", {})
            tokens = usage.get("total_tokens", len(content.split()))

            return LLMResponse(
                content=content,
                provider="openrouter",
                model=provider.model,
                tokens_used=tokens
            )

        raise ValueError("Invalid OpenRouter response")

    async def _call_provider(self, provider_name: str, request: LLMRequest) -> LLMResponse:
        """Route to specific provider handler."""
        handlers = {
            "gemini": self._call_gemini,
            "groq": self._call_groq,
            "openrouter": self._call_openrouter
        }

        handler = handlers.get(provider_name)
        if not handler:
            raise ValueError(f"No handler for provider: {provider_name}")

        return await handler(request)

    def _check_rate_limit(self, provider_name: str) -> bool:
        """Check if provider is under rate limit."""
        limiter = self.rate_limiters.get(provider_name)
        if not limiter:
            return True
        return limiter.is_allowed()

    def _check_daily_budget(self, provider_name: str, tokens: int) -> bool:
        """Check if under daily token budget."""
        used = self.daily_token_usage.get(provider_name, 0)
        return (used + tokens) <= self.daily_budget_tokens

    def _consume_tokens(self, provider_name: str, tokens: int):
        """Consume tokens from daily budget."""
        self.daily_token_usage[provider_name] = self.daily_token_usage.get(provider_name, 0) + tokens

    async def generate(
        self,
        prompt: str,
        schema_name: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
        provider_override: Optional[str] = None
    ) -> LLMResponse:
        """
        Generate LLM response with fallback chain.

        Args:
            prompt: The prompt to send
            schema_name: Expected response schema for validation
            temperature: Model temperature
            max_tokens: Maximum tokens to use
            provider_override: Force specific provider

        Returns:
            LLMResponse with generated content
        """
        self._init_http_client()

        request = LLMRequest(
            prompt=prompt,
            schema_name=schema_name,
            temperature=temperature,
            max_tokens=max_tokens or self.max_tokens_per_call
        )

        # Determine provider order
        if provider_override:
            providers_to_try = [provider_override]
        else:
            providers_to_try = self.get_provider_order() or list(self.providers.keys())

        last_error = None
        for provider_name in providers_to_try:
            provider = self.providers.get(provider_name)
            if not provider:
                continue

            # Check rate limits
            if not self._check_rate_limit(provider_name):
                logger.warning(f"Rate limit exceeded for {provider_name}")
                continue

            # Check daily budget
            if not self._check_daily_budget(provider_name, request.max_tokens or 1000):
                logger.warning(f"Daily budget exceeded for {provider_name}")
                continue

            try:
                response = await self._call_provider(provider_name, request)
                self._consume_tokens(provider_name, response.tokens_used)

                # Validate schema if requested
                if schema_name:
                    response = await self._validate_response(response, schema_name)

                # Track usage
                self._log_usage(provider_name, provider.model, response.tokens_used)

                return response

            except Exception as e:
                last_error = e
                logger.error(f"Error calling {provider_name}: {e}")
                continue

        # All providers failed
        raise RuntimeError(f"All providers failed: {last_error}")

    async def _validate_response(self, response: LLMResponse, schema_name: str) -> LLMResponse:
        """Validate response against schema and attempt repair."""
        try:
            if schema_name == "mockup_copy":
                SchemaValidator.validate_mockup_copy(response.content)
            elif schema_name == "email_subject":
                SchemaValidator.validate_email_subject(response.content)
            # Add more schemas as needed
        except ValidationError as e:
            logger.warning(f"Schema validation failed, attempting repair: {e}")
            # Could implement repair logic here
            raise
        except Exception as e:
            logger.warning(f"JSON parsing failed: {e}")
            # Attempt JSON repair
            response.content = SchemaValidator.repair_json(response.content)

        return response

    def _log_usage(self, provider: str, model: str, tokens: int):
        """Log usage to database or stats."""
        logger.info(f"LLM usage: {provider}/{model} - {tokens} tokens")

    async def generate_with_cache(
        self,
        prompt: str,
        schema_name: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
        provider_override: Optional[str] = None
    ) -> LLMResponse:
        """Generate with caching enabled."""
        # Check cache first
        if not provider_override:
            # Use default provider for cache lookup
            default_provider = list(self.providers.keys())[0] if self.providers else "gemini"
        else:
            default_provider = provider_override

        cache_key_prompt = prompt
        cached = self.cache.get(default_provider, "default", cache_key_prompt)

        if cached:
            return LLMResponse(
                content=cached.response,
                provider=cached.provider,
                model=cached.model,
                tokens_used=cached.tokens_used,
                cached=True
            )

        # Generate fresh response
        response = await self.generate(
            prompt=prompt,
            schema_name=schema_name,
            temperature=temperature,
            max_tokens=max_tokens,
            provider_override=provider_override
        )

        # Cache the response
        target_provider = provider_override or default_provider
        target_model = self.providers.get(target_provider)
        target_model = target_model.model if target_model else "default"

        self.cache.set(
            provider=target_provider,
            model=target_model,
            prompt=prompt,
            response=response.content,
            tokens_used=response.tokens_used
        )

        return response


# Convenience function
async def generate_mockup_copy(
    business_name: str,
    city: str,
    phone: str,
    address: str,
    province: str,
    review_count: int,
    google_rating: float,
    niche: str,
    owner_name: Optional[str] = None
) -> Dict[str, Any]:
    """Generate mockup copy for a business using LLM."""
    prompt = get_prompt(
        "mockup_copy",
        business_name=business_name,
        city=city,
        phone=phone or "N/A",
        address=address or "N/A",
        province=province or "N/A",
        review_count=review_count or 0,
        google_rating=google_rating or 0,
        niche=niche
    )

    gateway = LLMGateway()  # Auto-configures from env vars

    try:
        response = await gateway.generate(
            prompt=prompt,
            schema_name="mockup_copy",
            temperature=0.7
        )

        return json.loads(response.content)
    finally:
        if gateway._http_client:
            await gateway._http_client.aclose()