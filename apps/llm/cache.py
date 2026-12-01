"""Response caching for LLM calls."""
import hashlib
import json
import logging
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta
from typing import Optional, Dict, Any

logger = logging.getLogger(__name__)

# Default TTL: 7 days for cache entries
DEFAULT_TTL_SECONDS = 7 * 24 * 60 * 60


@dataclass
class CachedResponse:
    """Cached LLM response."""
    response: str
    provider: str
    model: str
    created_at: datetime
    expires_at: datetime
    tokens_used: int
    prompt_hash: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            'response': self.response,
            'provider': self.provider,
            'model': self.model,
            'created_at': self.created_at.isoformat(),
            'expires_at': self.expires_at.isoformat(),
            'tokens_used': self.tokens_used,
            'prompt_hash': self.prompt_hash
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'CachedResponse':
        return cls(
            response=data['response'],
            provider=data['provider'],
            model=data['model'],
            created_at=datetime.fromisoformat(data['created_at']),
            expires_at=datetime.fromisoformat(data['expires_at']),
            tokens_used=data.get('tokens_used', 0),
            prompt_hash=data['prompt_hash']
        )


class LLMResponseCache:
    """In-memory cache for LLM responses with optional Redis backend."""

    def __init__(self, ttl_seconds: int = DEFAULT_TTL_SECONDS):
        self.ttl_seconds = ttl_seconds
        self._cache: Dict[str, CachedResponse] = {}
        self._hits = 0
        self._misses = 0

    def _hash_key(self, provider: str, model: str, prompt: str) -> str:
        """Generate cache key from request parameters."""
        key_data = f"{provider}:{model}:{prompt}"
        return hashlib.sha256(key_data.encode('utf-8')).hexdigest()

    def get(self, provider: str, model: str, prompt: str) -> Optional[CachedResponse]:
        """Get cached response if exists and not expired."""
        key = self._hash_key(provider, model, prompt)

        if key in self._cache:
            cached = self._cache[key]
            if datetime.utcnow() < cached.expires_at:
                self._hits += 1
                logger.debug(f"Cache HIT for {provider}/{model}")
                return cached
            else:
                # Expired, remove it
                del self._cache[key]

        self._misses += 1
        return None

    def set(self, provider: str, model: str, prompt: str, response: str,
            tokens_used: int = 0) -> CachedResponse:
        """Cache an LLM response."""
        now = datetime.utcnow()
        key = self._hash_key(provider, model, prompt)

        cached = CachedResponse(
            response=response,
            provider=provider,
            model=model,
            created_at=now,
            expires_at=now + timedelta(seconds=self.ttl_seconds),
            tokens_used=tokens_used,
            prompt_hash=hashlib.md5(prompt.encode()).hexdigest()
        )

        self._cache[key] = cached
        logger.debug(f"Cached response for {provider}/{model}")
        return cached

    def invalidate(self, provider: Optional[str] = None):
        """Clear cache, optionally for specific provider."""
        if provider:
            keys_to_remove = [k for k, v in self._cache.items() if v.provider == provider]
            for key in keys_to_remove:
                del self._cache[key]
        else:
            self._cache.clear()

    def cleanup_expired(self) -> int:
        """Remove expired entries. Returns count of removed entries."""
        now = datetime.utcnow()
        expired_keys = [k for k, v in self._cache.items() if now >= v.expires_at]
        for key in expired_keys:
            del self._cache[key]
        return len(expired_keys)

    def get_stats(self) -> Dict[str, Any]:
        """Get cache statistics."""
        total = self._hits + self._misses
        hit_rate = (self._hits / total * 100) if total > 0 else 0
        return {
            'size': len(self._cache),
            'hits': self._hits,
            'misses': self._misses,
            'hit_rate_percent': round(hit_rate, 2)
        }

    def clear(self):
        """Clear all cached responses."""
        self._cache.clear()
        self._hits = 0
        self._misses = 0

    def serialize(self) -> Dict[str, Any]:
        """Serialize cache to dictionary for storage."""
        return {k: v.to_dict() for k, v in self._cache.items()}

    def deserialize(self, data: Dict[str, Any]):
        """Deserialize cache from dictionary."""
        self._cache = {k: CachedResponse.from_dict(v) for k, v in data.items()}