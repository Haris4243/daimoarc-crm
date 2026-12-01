"""Tests for the enrichment module."""
import pytest
import asyncio
from unittest.mock import AsyncMock, patch, MagicMock

from apps.enrichment.enricher import EnrichCompanyService, EnrichmentResult
from apps.enrichment.website_analyzer import WebsiteAnalyzer, WebsiteAnalysis
from apps.api import database as db_module


@pytest.mark.asyncio
async def test_enrich_company_company_not_found():
    """Test enrichment when company doesn't exist."""
    with patch.object(db_module, 'async_session_maker') as mock_session:
        mock_session.return_value.__aenter__.return_value.get = AsyncMock(return_value=None)

        result = await EnrichCompanyService().enrich_company("non-existent-id")

        assert result.success is False
        assert "not found" in result.error.lower()


@pytest.mark.asyncio
async def test_enrich_company_no_website():
    """Test enrichment when company has no website."""
    service = EnrichCompanyService()
    mock_company = MagicMock()
    mock_company.website_url = None

    with patch.object(db_module, 'async_session_maker') as mock_session_factory:
        async_session = AsyncMock()
        async_session.get = AsyncMock(return_value=mock_company)
        mock_session_factory.return_value.__aenter__ = AsyncMock(return_value=async_session)

        result = await service.enrich_company("test-id")
        await service.close()

        assert result.success is False
        assert "No website URL" in result.error


@pytest.mark.asyncio
async def test_enrich_company_success():
    """Test successful enrichment."""
    service = EnrichCompanyService()

    # Mock HTTP response
    mock_response = MagicMock()
    mock_response.text = '<html><head><title>Test Company</title></head><body>Contact: info@test.com</body></html>'
    mock_response.raise_for_status = MagicMock()
    mock_response.request.url.scheme = 'https'

    mock_company = MagicMock()
    mock_company.website_url = "https://testcompany.com"
    mock_company.owner_name = None

    with patch.object(db_module, 'async_session_maker') as mock_session_factory, \
         patch.object(service.client, 'get', return_value=mock_response):

        async_session = AsyncMock()
        async_session.get = AsyncMock(return_value=mock_company)
        async_session.commit = AsyncMock()
        mock_session_factory.return_value.__aenter__ = AsyncMock(return_value=async_session)

        result = await service.enrich_company("test-id")
        await service.close()

        assert result.success is True


def test_normalize_url():
    """Test URL normalization."""
    service = EnrichCompanyService()

    assert service._normalize_url("example.com") == "https://example.com"
    assert service._normalize_url("http://example.com") == "http://example.com"
    assert service._normalize_url("https://example.com/") == "https://example.com"


@pytest.mark.asyncio
async def test_website_analyzer_analyze():
    """Test website analysis."""
    import httpx
    analyzer = WebsiteAnalyzer()

    mock_response = MagicMock()
    mock_response.text = '<html><head><title>Test</title><meta name="description" content="Test site"></head><body>Contact: test@example.com</body></html>'
    mock_response.raise_for_status = MagicMock()
    mock_response.status_code = 200
    mock_response.content = b'<html>...</html>'
    mock_response.request.url.scheme = 'https'

    with patch.object(analyzer.client, 'get', return_value=mock_response):
        result = await analyzer.analyze("https://testcompany.com")
        await analyzer.close()

        assert result.is_reachable is True
        assert result.status_code == 200
        assert result.has_ssl is True
        assert result.title == "Test"


@pytest.mark.asyncio
async def test_website_analyzer_error():
    """Test website analysis with HTTP error."""
    import httpx
    analyzer = WebsiteAnalyzer()

    with patch.object(analyzer.client, 'get', side_effect=httpx.HTTPError("Connection failed")):
        result = await analyzer.analyze("https://failed.com")
        await analyzer.close()

        assert result.is_reachable is False


@pytest.mark.asyncio
async def test_extract_email():
    """Test email extraction from HTML."""
    service = EnrichCompanyService()

    # Test mailto link extraction
    soup = MagicMock()
    soup.css.return_value = [MagicMock(text="test@example.com")]
    result = service._extract_email(soup)
    assert result == "test@example.com"

    # Test text pattern extraction
    soup.css.return_value = []
    soup.text.return_value = "Contact us at info@company.com for help"
    result = service._extract_email(soup)
    assert result == "info@company.com"


@pytest.mark.asyncio
async def test_extract_social_urls():
    """Test social URL extraction."""
    service = EnrichCompanyService()
    soup = MagicMock()
    soup.html.return_value = 'facebook.com/testpage instagram.com/testprofile'

    result = service._extract_social_urls(soup)

    assert 'facebook_url' in result or 'instagram_url' in result


def test_compute_quality_score():
    """Test quality score computation."""
    service = EnrichCompanyService()

    soup = MagicMock()
    soup.html.return_value = '<html>contact website</html>'
    soup.css.side_effect = lambda selector: [MagicMock()] if selector == 'title' else []

    response = MagicMock()
    response.request.url.scheme = 'https'

    score = service._compute_quality_score(soup, response)

    assert 0 <= score <= 100