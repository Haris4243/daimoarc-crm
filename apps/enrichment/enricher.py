"""Company enrichment service for DaimoArc CRM."""
import asyncio
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional, Dict, Any, List
from urllib.parse import urlparse

import httpx
from selectolax.lexbor import LexborHTMLParser as HTMLParser

from ..api.models import Company, WebsiteType, WebsiteStatus, CompanyStatus, ScrapeJobStatus
from ..api import database as db_module

logger = logging.getLogger(__name__)


@dataclass
class EnrichmentResult:
    """Result of enriching a company record."""
    company_id: str
    success: bool
    updated_fields: List[str] = field(default_factory=list)
    website_url: Optional[str] = None
    email: Optional[str] = None
    social_urls: Dict[str, str] = field(default_factory=dict)
    owner_name: Optional[str] = None
    confidence: int = 0
    audit_score: Optional[int] = None
    error: Optional[str] = None


class EnrichCompanyService:
    """Enriches company data by crawling their website and extracting info."""

    USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"

    def __init__(self, timeout: float = 30.0, max_redirects: int = 3):
        self.timeout = timeout
        self.max_redirects = max_redirects
        self.client = httpx.AsyncClient(
            timeout=timeout,
            follow_redirects=True,
            headers={"User-Agent": self.USER_AGENT}
        )

    async def close(self):
        await self.client.aclose()

    async def enrich_company(self, company_id: str) -> EnrichmentResult:
        """Enrich a single company record by website analysis."""
        result = EnrichmentResult(company_id=company_id, success=False)

        async with db_module.async_session_maker() as db:
            company = await db.get(Company, company_id)
            if not company:
                result.error = f"Company {company_id} not found"
                return result

            # Skip if already enriched and has website
            if company.website_url and not company.website_url.startswith("http"):
                # Website needs normalization
                company.website_url = self._normalize_url(company.website_url)

            url = company.website_url
            if not url:
                result.error = "No website URL available"
                return result

            try:
                # Analyze the website
                analysis = await self._analyze_website(url)

                # Update company with enrichment data
                update_fields = []

                if analysis.get('email'):
                    company.website_url = company.website_url or url
                    update_fields.append('website_url')

                if analysis.get('email') and not company.owner_name:
                    company.owner_name = analysis.get('owner_name')
                    company.owner_name_source = 'website_html'
                    company.owner_name_confidence = analysis.get('confidence', 50)
                    update_fields.extend(['owner_name', 'owner_name_source', 'owner_name_confidence'])

                # Update social URLs if found
                social_updates = {}
                for platform, social_url in analysis.get('social_urls', {}).items():
                    col_name = f"{platform}_url"
                    current = getattr(company, col_name, None)
                    if social_url and not current:
                        setattr(company, col_name, social_url)
                        social_updates[col_name] = social_url

                if social_updates:
                    update_fields.extend(social_updates.keys())
                    company.other_social_json = {f"{k}_url": v for k, v in social_updates.items()}

                # Compute quality score
                if analysis.get('quality_score') is not None:
                    company.website_status = WebsiteStatus.OK if analysis['quality_score'] >= 70 else WebsiteStatus.WEAK
                    update_fields.extend(['website_status'])

                company.status = CompanyStatus.ENRICHED if company.status == CompanyStatus.NEW else company.status
                if 'status' not in update_fields:
                    update_fields.append('status')

                result.updated_fields = update_fields
                result.success = True

                if social_updates:
                    result.social_urls = social_updates
                result.email = analysis.get('email')
                result.owner_name = company.owner_name
                result.confidence = company.owner_name_confidence or 0

                await db.commit()
                logger.info(f"Enriched company {company_id}, updated: {update_fields}")

            except Exception as e:
                result.error = str(e)
                logger.error(f"Error enriching company {company_id}: {e}")

        return result

    def _normalize_url(self, url: str) -> str:
        """Normalize URL format."""
        url = url.strip()
        if not url.startswith(("http://", "https://")):
            url = "https://" + url
        try:
            parsed = urlparse(url)
            path = parsed.path.rstrip('/') if parsed.path else ''
            return f"{parsed.scheme}://{parsed.netloc}{path}"
        except Exception:
            return url

    async def _analyze_website(self, url: str) -> Dict[str, Any]:
        """Analyze a website for email extraction and quality metrics."""
        try:
            response = await self.client.get(url, timeout=self.timeout)
            response.raise_for_status()
            html = response.text
            soup = HTMLParser(html)

            result = {
                'email': self._extract_email(soup),
                'owner_name': self._extract_owner_name(soup),
                'social_urls': self._extract_social_urls(soup),
                'quality_score': self._compute_quality_score(soup, response),
                'confidence': 0
            }

            # Compute confidence based on data found
            data_points = sum([
                bool(result['email']),
                bool(result['owner_name']),
                len(result['social_urls']) > 0,
            ])
            result['confidence'] = min(100, data_points * 40)

            return result

        except httpx.HTTPError as e:
            logger.warning(f"HTTP error for {url}: {e}")
            return {'email': None, 'owner_name': None, 'social_urls': {}, 'quality_score': 0, 'confidence': 0}
        except Exception as e:
            logger.error(f"Analysis error for {url}: {e}")
            return {'email': None, 'owner_name': None, 'social_urls': {}, 'quality_score': 0, 'confidence': 0}

    def _extract_email(self, soup: HTMLParser) -> Optional[str]:
        """Extract email from HTML using multiple strategies."""

        # Strategy 1: Look for mailto links
        for a in soup.css('a[href^="mailto:"]'):
            email = a.text
            if email and '@' in email:
                return email

        # Strategy 2: Look for email in text patterns
        text = soup.text()
        email_pattern = r'[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}'
        matches = re.findall(email_pattern, text)
        return matches[0] if matches else None

    def _extract_owner_name(self, soup: HTMLParser) -> Optional[str]:
        """Extract owner name from HTML."""

        # Strategy 1: Look for "proprietario", "owner", "priomena"
        for selector in ['h1', 'h2', '.proprietario, .owner, .priomena, .team, .about']:
            for el in soup.css(selector):
                text = el.text().strip()
                if text and len(text.split()) <= 4:  # Likely a name
                    return text

        return None

    def _extract_social_urls(self, soup: HTMLParser) -> Dict[str, str]:
        """Extract social media URLs."""
        socials = {}
        platform_patterns = {
            'facebook_url': r'facebook\.com/([^\s"\'>]+)',
            'instagram_url': r'instagram\.com/([^\s"\'>]+)',
            'linkedin_url': r'linkedin\.com/[^\s"\'>]+/in/([^\s"\'>]+)',
        }

        text = soup.html() if soup.html() else ''
        for col, pattern in platform_patterns.items():
            matches = re.findall(pattern, text, re.IGNORECASE)
            if matches:
                socials[col] = matches[0]

        return socials

    def _compute_quality_score(self, soup: HTMLParser, response) -> int:
        """Compute website quality score (0-100)."""
        score = 50  # Base score

        html = soup.html() or ''
        has_title = bool(soup.css('title'))
        has_h1 = bool(soup.css('h1'))
        has_meta = bool(soup.css('meta[name="description"]'))
        is_https = response.request.url.scheme == 'https' if hasattr(response, 'request') else True

        if is_https:
            score += 10
        if has_title:
            score += 10
        if has_h1:
            score += 10
        if has_meta:
            score += 10
        if 'contact' in html.lower():
            score += 10
        if 'whatsapp' in html.lower():
            score += 10
        if 'telefono' in html.lower() or 'tel:' in html:
            score += 10

        return min(100, score)


async def enrich_company(company_id: str) -> EnrichmentResult:
    """Convenience function to enrich a single company."""
    service = EnrichCompanyService()
    try:
        return await service.enrich_company(company_id)
    finally:
        await service.close()