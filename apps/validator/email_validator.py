"""Email validation pipeline with confidence scoring."""
import re
import socket
import logging
from dataclasses import dataclass, field
from typing import Optional, Dict, Any, List
from urllib.parse import urlparse

import httpx
from email_validator import validate_email as email_validate, EmailNotValidError

from .disposable_domains import DISPOSABLE_DOMAINS, is_disposable_domain

logger = logging.getLogger(__name__)

# Role-based email patterns to detect
ROLE_PATTERNS = [
    r'^info@', r'^contact@', r'^support@', r'^admin@', r'^sales@',
    r'^billing@', r'^help@', r'^service@', r'^hello@', r'^team@',
    r'^office@', r'^ reception@', r'^email@', r'^webmaster@',
]

# Domain patterns for parked/dead domains
PARKED_PATTERNS = [
    'parkingpage.com', 'godaddy.com', 'namecheap.com', 'whoisxmlapi.com',
    'sedo.com', 'afternic.com', 'dan.com', 'goDaddy', 'parkingpage'
]


@dataclass
class ValidationResult:
    """Result of email validation."""
    email: str
    is_valid: bool
    confidence: int = 0  # 0-100
    reason: Optional[str] = None
    details: Dict[str, Any] = field(default_factory=dict)
    syntax_ok: bool = False
    is_disposable: bool = False
    is_role: bool = False
    mx_found: bool = False
    domain_matches_site: bool = False
    verification_status: str = "unknown"  # valid/risky/invalid


@dataclass
class MXRecord:
    """MX record information."""
    domain: str
    mail_servers: List[str]
    priority_map: Dict[int, str]


class EmailValidator:
    """Validates email addresses with confidence scoring."""

    def __init__(self, timeout: float = 5.0, max_redirects: int = 3):
        self.timeout = timeout
        self.max_redirects = max_redirects
        self.mx_cache: Dict[str, MXRecord] = {}
        self.http_client = httpx.AsyncClient(
            timeout=timeout,
            follow_redirects=max_redirects,
        )

    async def close(self):
        await self.http_client.aclose()

    async def validate(self, email: str, business_domain: Optional[str] = None) -> ValidationResult:
        """
        Validate an email address and return confidence score.

        Args:
            email: Email address to validate
            business_domain: Optional business domain to verify match

        Returns:
            ValidationResult with validation details and confidence score
        """
        result = ValidationResult(email=email, is_valid=False)

        # 1. Syntax validation
        try:
            validated = email_validate(email, check_deliverability=False)
            result.email = validated.email
            result.syntax_ok = True
            result.details['normalized'] = validated.email
        except EmailNotValidError as e:
            result.reason = f"Invalid syntax: {str(e)}"
            result.details['syntax_error'] = str(e)
            return result

        # 2. Check for disposable domains
        domain = result.email.split('@')[1].lower()
        result.is_disposable = is_disposable_domain(domain)
        if result.is_disposable:
            result.reason = "Disposable email domain"
            result.verification_status = "invalid"
            return result

        # 3. Check for role-based emails
        result.is_role = any(re.match(pattern, result.email, re.I) for pattern in ROLE_PATTERNS)

        # 4. MX lookup with caching
        mx_result = await self._check_mx(domain)
        result.mx_found = mx_result is not None
        if mx_result:
            result.details['mx_servers'] = mx_result.mail_servers

        # 5. Domain sanity check (parked/for-sale)
        if await self._is_parked_domain(domain):
            result.reason = "Domain appears parked/for-sale"
            result.verification_status = "invalid"
            return result

        # 6. Domain matches business site (if provided)
        if business_domain:
            business_domain = business_domain.lower().rstrip('/')
            result.domain_matches_site = domain == business_domain
            result.details['domain_matches_site'] = result.domain_matches_site

        # 7. Calculate confidence score
        confidence = 0
        score_factors = []

        # Email on business domain = high confidence
        if result.domain_matches_site:
            confidence += 40
            score_factors.append("domain_match")

        # Email found on business site = medium-high
        if domain == business_domain:
            confidence += 30
            score_factors.append("business_domain")

        # MX records found = good
        if result.mx_found:
            confidence += 15
            score_factors.append("mx_found")

        # Not disposable = good
        if not result.is_disposable:
            confidence += 10
            score_factors.append("not_disposable")

        # Not role-based (can still be valid but less certain for outreach)
        if not result.is_role:
            confidence += 5
            score_factors.append("not_role")

        result.confidence = min(100, confidence)
        result.details['confidence_factors'] = score_factors

        # 8. Determine final status
        if result.mx_found and result.syntax_ok and not result.is_disposable:
            result.is_valid = True
            result.verification_status = "valid" if result.confidence >= 70 else "risky"
        else:
            result.verification_status = "invalid" if not result.mx_found else "risky"
            result.reason = "MX record not found" if not result.mx_found else "Low confidence"

        return result

    async def _check_mx(self, domain: str) -> Optional[MXRecord]:
        """Check MX records for a domain with caching."""
        if domain in self.mx_cache:
            return self.mx_cache[domain]

        try:
            # Use public DNS resolver
            answers = await self._dns_query(domain, 'MX')
            if answers:
                mail_servers = []
                priority_map = {}
                for record in answers:
                    server = str(record.host)
                    priority = int(record.priority)
                    mail_servers.append(server)
                    priority_map[priority] = server

                mx_record = MXRecord(domain=domain, mail_servers=mail_servers, priority_map=priority_map)
                self.mx_cache[domain] = mx_record
                return mx_record
        except Exception as e:
            logger.debug(f"MX lookup failed for {domain}: {e}")

        return None

    async def _dns_query(self, domain: str, record_type: str) -> List:
        """Perform DNS query using public resolver."""
        import aiodns

        try:
            resolver = aiodns.DNSResolver()
            result = await resolver.query(domain, record_type.upper())
            return list(result) if isinstance(result, list) else [result]
        except Exception:
            return []

    async def _is_parked_domain(self, domain: str) -> bool:
        """Check if domain appears to be parked/for-sale."""
        try:
            response = await self.http_client.get(
                f"http://{domain}",
                timeout=3.0,
                follow_redirects=True
            )

            # Check for parked domain indicators
            content = response.text.lower()
            for pattern in PARKED_PATTERNS:
                if pattern.lower() in content:
                    return True

            # Check for common parked pages
            if response.status_code == 200:
                if any(phrase in content for phrase in [
                    'parking page', 'this domain is for sale',
                    'domain parking', 'parked domain',
                    'buy this domain', 'available for registration'
                ]):
                    return True

        except Exception:
            pass

        return False

    def invalidate_cache(self, domain: Optional[str] = None):
        """Clear MX cache, optionally for specific domain."""
        if domain and domain in self.mx_cache:
            del self.mx_cache[domain]
        else:
            self.mx_cache.clear()


async def validate_email(email: str, business_domain: Optional[str] = None) -> ValidationResult:
    """Convenience function to validate an email address."""
    validator = EmailValidator()
    try:
        return await validator.validate(email, business_domain)
    finally:
        await validator.close()