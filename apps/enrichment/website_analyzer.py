"""Website analyzer for quality scoring and content extraction."""
import re
from dataclasses import dataclass, field
from typing import Optional, Dict, Any, List
from urllib.parse import urlparse

import httpx
from selectolax.lexbor import LexborHTMLParser as HTMLParser

from ..api.models import WebsiteStatus


@dataclass
class WebsiteAnalysis:
    """Result of analyzing a website."""
    url: str
    status_code: int = 0
    is_reachable: bool = False
    quality_score: int = 0
    has_contact_page: bool = False
    has_ssl: bool = False
    page_size_kb: float = 0.0
    title: Optional[str] = None
    description: Optional[str] = None
    h1_count: int = 0
    contact_methods: List[str] = field(default_factory=list)
    social_links: Dict[str, str] = field(default_factory=dict)
    email: Optional[str] = None
    owner_name: Optional[str] = None
    error: Optional[str] = None


class WebsiteAnalyzer:
    """Analyzes website quality and extracts contact information."""

    USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"

    def __init__(self, timeout: float = 15.0):
        self.timeout = timeout
        self.client = httpx.AsyncClient(
            timeout=timeout,
            follow_redirects=True,
            headers={"User-Agent": self.USER_AGENT}
        )

    async def close(self):
        await self.client.aclose()

    async def analyze(self, url: str) -> WebsiteAnalysis:
        """Analyze a website and return quality metrics."""
        analysis = WebsiteAnalysis(url=url)

        normalized_url = self._normalize_url(url)

        try:
            response = await self.client.get(normalized_url)
            analysis.status_code = response.status_code
            analysis.is_reachable = 200 <= response.status_code < 400

            if response.headers.get('content-security-policy') or normalized_url.startswith('https://'):
                analysis.has_ssl = normalized_url.startswith('https://')
            else:
                analysis.page_size_kb = len(response.content) / 1024

            if analysis.is_reachable:
                analysis = await self._parse_content(response, analysis)

            analysis.quality_score = self._compute_score(analysis)

        except httpx.HTTPError as e:
            analysis.error = str(e)
        except Exception as e:
            analysis.error = f"Analysis error: {e}"

        return analysis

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

    async def _parse_content(self, response: httpx.Response, analysis: WebsiteAnalysis) -> WebsiteAnalysis:
        """Parse HTML content and extract information."""
        soup = HTMLParser(response.text)

        title_el = soup.css('title')
        if title_el:
            analysis.title = title_el[0].text().strip()

        meta_desc = soup.css('meta[name="description"], meta[property="og:description"]')
        if meta_desc:
            analysis.description = meta_desc[0].attr('content', '').strip()

        analysis.h1_count = len(soup.css('h1'))

        # Score quality based on content
        text = soup.text()

        # Contact page detection
        contact_patterns = [r'contact', r'/contatti', r'/contact']
        for pattern in contact_patterns:
            if re.search(pattern, text, re.IGNORECASE):
                analysis.has_contact_page = True
                break

        # Email extraction
        email_pattern = r'[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}'
        emails = re.findall(email_pattern, text)
        if emails:
            analysis.email = emails[0]

        # Owner name extraction
        for sel in ['h1', '.proprietario, .owner, .priomena, .team']:
            els = soup.css(sel)
            for el in els:
                name = el.text().strip()
                if name and len(name.split()) <= 4:
                    analysis.owner_name = name
                    break
            if analysis.owner_name:
                break

        # Contact methods
        if 'telefono' in text.lower() or 'tel:' in soup.html():
            analysis.contact_methods.append('phone')
        if 'whatsapp' in text.lower():
            analysis.contact_methods.append('whatsapp')
        if analysis.email:
            analysis.contact_methods.append('email')

        # Social links
        html = soup.html() or ''
        social_patterns = {
            'facebook_url': r'facebook\.com/([^\s"\'>]+)',
            'instagram_url': r'instagram\.com/([^\s"\'>]+)',
            'linkedin_url': r'linkedin\.com/[^\s"\'>]+/in/([^\s"\'>]+)',
        }
        for col, pattern in social_patterns.items():
            matches = re.findall(pattern, html, re.IGNORECASE)
            if matches:
                analysis.social_links[col] = matches[0]

        return analysis

    def _compute_score(self, analysis: WebsiteAnalysis) -> int:
        """Compute website quality score (0-100)."""
        score = 50

        if analysis.is_reachable:
            score += 15
        if analysis.has_ssl:
            score += 10
        if analysis.title:
            score += 10
        if analysis.description:
            score += 10
        if analysis.h1_count > 0:
            score += 10
        if analysis.has_contact_page:
            score += 10
        if analysis.email:
            score += 10
        if 'phone' in analysis.contact_methods:
            score += 5
        if 'whatsapp' in analysis.contact_methods:
            score += 5

        return min(100, score)


async def analyze_website(url: str) -> WebsiteAnalysis:
    """Convenience function to analyze a website."""
    analyzer = WebsiteAnalyzer()
    try:
        return await analyzer.analyze(url)
    finally:
        await analyzer.close()