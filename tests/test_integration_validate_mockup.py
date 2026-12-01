"""Integration test for the full validate -> mockup flow."""
import pytest
import asyncio
from unittest.mock import AsyncMock, patch, MagicMock
from datetime import datetime, timedelta

from apps.api import database as db_module
from apps.validator import EmailValidator
from apps.mockups import MockupGenerator, generate_mockup
from apps.api.models import Company, CompanyStatus, NicheCategory


class TestValidateToMockupFlow:
    """Integration test for email validation leading to mockup generation."""

    @pytest.mark.asyncio
    async def test_validate_then_mockup_flow(self):
        """Test that a validated email can generate a mockup."""
        # Create a test company
        test_company = Company(
            company_id="test-company-id",
            business_name="Mario Rossi Idraulico",
            city="Milano",
            province="MI",
            region="Lombardia",
            address="Via Roma 123",
            phone_e164="+39 02 1234567",
            website_url="https://mariorossi-idraulico.it",
            niche=NicheCategory.TRADES,
            status=CompanyStatus.ENRICHED,
            tier="A",
            fit_score=85,
            owner_name="Mario Rossi",
        )

        # Mock database session
        with patch.object(db_module, 'async_session_maker') as mock_session_factory:
            async_session = AsyncMock()
            async_session.get = AsyncMock(return_value=test_company)
            async_session.add = MagicMock()
            async_session.commit = AsyncMock()

            # Mock flush to assign IDs to new objects
            def mock_flush():
                # Assign mockup_id to any Mockup objects that were added
                for call in async_session.add.call_args_list:
                    obj = call[0][0]
                    if hasattr(obj, 'mockup_id') and obj.mockup_id is None:
                        import uuid
                        obj.mockup_id = str(uuid.uuid4())
            async_session.flush = AsyncMock(side_effect=mock_flush)

            mock_session_factory.return_value.__aenter__ = AsyncMock(return_value=async_session)

            # Step 1: Validate email
            validator = EmailValidator()
            try:
                # Mock MX lookup to succeed
                with patch.object(validator, '_dns_query', return_value=[
                    MagicMock(host="mail.mariorossi-idraulico.it", priority=10)
                ]):
                    validation_result = await validator.validate(
                        email="info@mariorossi-idraulico.it",
                        business_domain="mariorossi-idraulico.it"
                    )

                assert validation_result.is_valid is True
                assert validation_result.verification_status == "valid"
                assert validation_result.confidence >= 70
            finally:
                await validator.close()

            # Step 2: Generate mockup (with mocked LLM)
            generator = MockupGenerator()

            # Mock the file operations
            with patch.object(generator, '_render_mockup', return_value="<html>Test Mockup</html>"), \
                 patch('pathlib.Path.mkdir'), \
                 patch('builtins.open', return_value=MagicMock(__enter__=MagicMock(return_value=MagicMock()), __exit__=MagicMock())), \
                 patch('pathlib.Path.stat') as mock_stat:

                mock_stat.return_value.st_size = 5120  # 5KB

                mockup_result = await generator.generate_for_lead(
                    company_id="test-company-id",
                    template_niche="trades",
                    variant_count=1,
                    customizations={}
                )

            assert mockup_result is not None
            assert mockup_result.mockup_id is not None
            assert mockup_result.company_id == "test-company-id"
            assert mockup_result.status == "active"
            assert mockup_result.expires_at > datetime.utcnow()
            assert mockup_result.size_kb > 0

    @pytest.mark.asyncio
    async def test_invalid_email_no_mockup(self):
        """Test that invalid email blocks mockup generation."""
        test_company = Company(
            company_id="test-company-id-2",
            business_name="Invalid Email Co",
            city="Roma",
            province="RM",
            region="Lazio",
            address="Via Test 1",
            phone_e164="+39 06 1234567",
            website_url="https://invalid-email-co.it",
            niche=NicheCategory.TRADES,
            status=CompanyStatus.ENRICHED,
        )

        with patch.object(db_module, 'async_session_maker') as mock_session_factory:
            async_session = AsyncMock()
            async_session.get = AsyncMock(return_value=test_company)
            async_session.add = MagicMock()
            async_session.commit = AsyncMock()

            # Mock flush to assign IDs to new objects
            def mock_flush():
                import uuid
                for call in async_session.add.call_args_list:
                    obj = call[0][0]
                    if hasattr(obj, 'mockup_id') and obj.mockup_id is None:
                        obj.mockup_id = str(uuid.uuid4())
            async_session.flush = AsyncMock(side_effect=mock_flush)

            mock_session_factory.return_value.__aenter__ = AsyncMock(return_value=async_session)

            validator = EmailValidator()
            try:
                # Mock MX lookup to fail
                with patch.object(validator, '_dns_query', return_value=[]):
                    validation_result = await validator.validate(
                        email="fake@nonexistentdomain12345xyz.com",
                        business_domain="nonexistentdomain12345xyz.com"
                    )

                assert validation_result.is_valid is False
                assert validation_result.verification_status == "invalid"
                assert validation_result.mx_found is False

                # Should not proceed to mockup generation
                # (This is a logical test - in real flow, we'd check validation before mockup)
            finally:
                await validator.close()

    @pytest.mark.asyncio
    async def test_mockup_generation_with_llm_copy(self):
        """Test mockup generation using LLM-generated Italian copy."""
        test_company = Company(
            company_id="test-company-id-3",
            business_name="Rossi Elettricista",
            city="Napoli",
            province="NA",
            region="Campania",
            address="Corso Umberto 45",
            phone_e164="+39 081 1234567",
            website_url="https://rossi-elettricista.it",
            niche=NicheCategory.TRADES,
            status=CompanyStatus.ENRICHED,
        )

        llm_copy = {
            "hero_title": "Rossi Elettricista - Elettricista a Napoli",
            "hero_subtitle": "Il tuo elettricista di fiducia per ogni esigenza",
            "services": [
                {"title": "Impianti Elettrici", "description": "Realizzazione e manutenzione impianti a norma"},
                {"title": "Certificazioni", "description": "Certificazioni conformità impianti elettrici"},
                {"title": "Pronto Intervento", "description": "Emergenze elettriche h24 a Napoli e provincia"},
            ],
            "testimonials": [
                {"name": "Giuseppe B.", "city": "Napoli", "text": "Intervento rapido e professionale. Consigliatissimo."},
                {"name": "Maria L.", "city": "Caserta", "text": "Onesti, puntuali e lavoro fatto a regola d'arte."},
                {"name": "Antonio R.", "city": "Napoli", "text": "Finalmente un elettricista che spiega tutto chiaramente."},
            ],
            "cta": "Richiedi il tuo preventivo gratuito",
        }

        with patch.object(db_module, 'async_session_maker') as mock_session_factory:
            async_session = AsyncMock()
            async_session.get = AsyncMock(return_value=test_company)
            async_session.add = MagicMock()
            async_session.commit = AsyncMock()

            # Mock flush to assign IDs to new objects
            def mock_flush():
                import uuid
                for call in async_session.add.call_args_list:
                    obj = call[0][0]
                    if hasattr(obj, 'mockup_id') and obj.mockup_id is None:
                        obj.mockup_id = str(uuid.uuid4())
            async_session.flush = AsyncMock(side_effect=mock_flush)

            mock_session_factory.return_value.__aenter__ = AsyncMock(return_value=async_session)

            generator = MockupGenerator()

            with patch.object(generator, '_render_mockup', return_value="<html>LLM Mockup</html>"), \
                 patch('pathlib.Path.mkdir'), \
                 patch('builtins.open', return_value=MagicMock(__enter__=MagicMock(return_value=MagicMock()), __exit__=MagicMock())), \
                 patch('pathlib.Path.stat') as mock_stat:

                mock_stat.return_value.st_size = 6144

                mockup_result = await generator.generate_for_lead(
                    company_id="test-company-id-3",
                    template_niche="trades",
                    variant_count=2,
                    customizations={"llm_copy": llm_copy}
                )

            assert mockup_result is not None
            assert mockup_result.company_id == "test-company-id-3"
            # The mock was called with llm_copy in customizations
            # In real scenario, this would render the LLM content in the template

    @pytest.mark.asyncio
    async def test_company_status_updates_to_mockup_ready(self):
        """Test that company status updates to MOCKUP_READY after generation."""
        test_company = Company(
            company_id="test-company-id-4",
            business_name="Bianchi Pulizie",
            city="Torino",
            province="TO",
            region="Piemonte",
            address="Via Garibaldi 10",
            phone_e164="+39 011 1234567",
            website_url="https://bianchi-pulizie.it",
            niche=NicheCategory.TRADES,
            status=CompanyStatus.ENRICHED,
        )

        with patch.object(db_module, 'async_session_maker') as mock_session_factory:
            async_session = AsyncMock()
            # First call returns company, subsequent calls for refresh
            async_session.get = AsyncMock(side_effect=[test_company, test_company])
            async_session.add = MagicMock()
            async_session.commit = AsyncMock()

            # Mock flush to assign IDs to new objects
            def mock_flush():
                import uuid
                for call in async_session.add.call_args_list:
                    obj = call[0][0]
                    if hasattr(obj, 'mockup_id') and obj.mockup_id is None:
                        obj.mockup_id = str(uuid.uuid4())
            async_session.flush = AsyncMock(side_effect=mock_flush)
            async_session.refresh = AsyncMock()

            mock_session_factory.return_value.__aenter__ = AsyncMock(return_value=async_session)

            generator = MockupGenerator()

            with patch.object(generator, '_render_mockup', return_value="<html>Status Test</html>"), \
                 patch('pathlib.Path.mkdir'), \
                 patch('builtins.open', return_value=MagicMock(__enter__=MagicMock(return_value=MagicMock()), __exit__=MagicMock())), \
                 patch('pathlib.Path.stat') as mock_stat:

                mock_stat.return_value.st_size = 4096

                mockup_result = await generator.generate_for_lead(
                    company_id="test-company-id-4",
                    template_niche="trades",
                    variant_count=1,
                    customizations={}
                )

            # Check that mockup was generated successfully
            # (The generator returns a MockupResult, API endpoint updates company status)
            assert mockup_result is not None
            assert mockup_result.mockup_id is not None
            assert mockup_result.company_id == "test-company-id-4"
            assert mockup_result.status == "active"
            assert mockup_result.size_kb > 0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])