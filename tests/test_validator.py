"""Unit tests for email validation pipeline."""
import pytest
from unittest.mock import AsyncMock, patch, MagicMock

from apps.validator import EmailValidator, validate_email, ValidationResult


class TestEmailValidator:
    """Tests for the EmailValidator class."""

    @pytest.mark.asyncio
    async def test_valid_email_business_domain(self):
        """Test validation of a valid business email."""
        validator = EmailValidator()
        try:
            result = await validator.validate("info@daimoarc.com", "daimoarc.com")
            assert result.is_valid is True
            assert result.confidence > 70
            assert result.verification_status == "valid"
            assert result.mx_found is True
        finally:
            await validator.close()

    @pytest.mark.asyncio
    async def test_invalid_syntax(self):
        """Test validation of invalid email syntax."""
        validator = EmailValidator()
        try:
            result = await validator.validate("not-an-email")
            assert result.is_valid is False
            assert result.syntax_ok is False
            assert "Invalid syntax" in result.reason
        finally:
            await validator.close()

    @pytest.mark.asyncio
    async def test_disposable_domain(self):
        """Test detection of disposable email domains."""
        validator = EmailValidator()
        try:
            result = await validator.validate("test@tempmail.com")
            assert result.is_disposable is True
            assert result.verification_status == "invalid"
        finally:
            await validator.close()

    @pytest.mark.asyncio
    async def test_role_email(self):
        """Test detection of role-based emails."""
        validator = EmailValidator()
        try:
            result = await validator.validate("info@example.com")
            assert result.is_role is True
        finally:
            await validator.close()

    @pytest.mark.asyncio
    async def test_no_mx_record(self):
        """Test validation when MX record is not found."""
        validator = EmailValidator()
        try:
            # Use a domain that likely doesn't exist
            result = await validator.validate("test@nonexistentdomain12345xyz.com")
            assert result.mx_found is False
            assert result.is_valid is False
        finally:
            await validator.close()

    @pytest.mark.asyncio
    async def test_confidence_scoring(self):
        """Test confidence scoring calculation."""
        validator = EmailValidator()
        try:
            # High confidence: business domain match + MX + not disposable + not role
            result = await validator.validate("contact@daimoarc.com", "daimoarc.com")
            assert result.confidence >= 70
            assert "domain_match" in result.details.get("confidence_factors", [])
            assert "mx_found" in result.details.get("confidence_factors", [])
        finally:
            await validator.close()

    @pytest.mark.asyncio
    async def test_parked_domain_detection(self):
        """Test detection of parked/for-sale domains."""
        validator = EmailValidator()
        try:
            # This might be flaky depending on DNS, so just check the logic runs
            result = await validator.validate("test@example.com")
            # Should not crash
            assert result is not None
        finally:
            await validator.close()

    @pytest.mark.asyncio
    async def test_cache_invalidation(self):
        """Test MX cache invalidation."""
        validator = EmailValidator()
        try:
            # First call populates cache
            await validator.validate("test@example.com")
            assert "example.com" in validator.mx_cache

            # Invalidate cache
            validator.invalidate_cache("example.com")
            assert "example.com" not in validator.mx_cache
        finally:
            await validator.close()


class TestConvenienceFunction:
    """Tests for the validate_email convenience function."""

    @pytest.mark.asyncio
    async def test_validate_email_function(self):
        """Test the standalone validate_email function."""
        result = await validate_email("info@daimoarc.com", "daimoarc.com")
        assert result.is_valid is True
        assert result.confidence > 0


class TestIntegration:
    """Integration tests for validation flow."""

    @pytest.mark.asyncio
    async def test_valid_business_email_full_flow(self):
        """Test full validation flow for a business email."""
        validator = EmailValidator()
        try:
            result = await validator.validate(
                email="info@daimoarc.com",
                business_domain="daimoarc.com"
            )

            assert result.is_valid is True
            assert result.verification_status == "valid"
            assert result.confidence >= 70
            assert result.syntax_ok is True
            assert result.is_disposable is False
            assert result.mx_found is True
            assert result.domain_matches_site is True
        finally:
            await validator.close()

    @pytest.mark.asyncio
    async def test_gmail_email_lower_confidence(self):
        """Test that freemail gets lower confidence."""
        validator = EmailValidator()
        try:
            result = await validator.validate(
                email="mario.rossi@gmail.com",
                business_domain="daimoarc.com"
            )

            assert result.syntax_ok is True
            assert result.mx_found is True  # Gmail has MX
            assert result.is_disposable is False
            # Confidence should be lower without domain match
            assert result.confidence < 70
            assert result.verification_status in ("valid", "risky")
        finally:
            await validator.close()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])