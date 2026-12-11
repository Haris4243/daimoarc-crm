"""Email composer with LLM-powered Italian copy generation."""
import json
import logging
from datetime import datetime
from typing import Dict, Any, List, Optional
from dataclasses import dataclass

from apps.llm.gateway import LLMGateway, LLMRequest
from apps.llm.prompts import get_prompt
from apps.llm.schemas import LLMSchemaValidator, EmailSubjectSchema, EmailOpenerSchema
from apps.api.settings_sync import get_mockup_base_url

logger = logging.getLogger(__name__)


@dataclass
class EmailDraft:
    """Draft email with all variants."""
    step_number: int
    subject_it: str
    body_it: str
    body_en: str
    subject_variants: List[str]
    opener_variants: List[str]
    qa_report: Dict[str, Any]
    variant_label: str = "A"


@dataclass
class VerifiedFacts:
    """Verified business facts for personalization."""
    business_name: str
    city: str
    province: str
    niche: str
    owner_name: Optional[str] = None
    review_count: Optional[int] = None
    google_rating: Optional[float] = None
    website_status: Optional[str] = None
    maps_rating: Optional[float] = None
    maps_reviews: Optional[int] = None
    website_weaknesses: List[str] = None

    def __post_init__(self):
        if self.website_weaknesses is None:
            self.website_weaknesses = []


class EmailComposer:
    """Composes cold outreach emails in Italian using LLM."""

    def __init__(
        self,
        gateway: Optional[LLMGateway] = None,
        formal_tone: bool = True,
        max_body_words: int = 130,
        min_body_words: int = 80,
        max_subject_chars: int = 60,
    ):
        self.gateway = gateway or LLMGateway()
        self.formal_tone = formal_tone
        self.max_body_words = max_body_words
        self.min_body_words = min_body_words
        self.max_subject_chars = max_subject_chars

    async def compose_sequence(
        self,
        facts: VerifiedFacts,
        mockup_url: str,
        campaign_id: str,
        variant_count: int = 2,
    ) -> List[EmailDraft]:
        """
        Generate a full 3-step email sequence with A/B variants.

        Args:
            facts: Verified business facts
            mockup_url: URL to the live mockup
            campaign_id: Campaign identifier
            variant_count: Number of A/B variants per step (2-3)

        Returns:
            List of EmailDraft for each step (1, 2, 3)
        """
        drafts = []

        # Step 1: Introduction
        drafts.append(await self._compose_step(
            step_number=1,
            facts=facts,
            mockup_url=mockup_url,
            template_name="introduction",
            variant_count=variant_count,
        ))

        # Step 2: Follow-up (day +4 business days)
        drafts.append(await self._compose_step(
            step_number=2,
            facts=facts,
            mockup_url=mockup_url,
            template_name="follow_up",
            variant_count=variant_count,
        ))

        # Step 3: Final (day +10 business days)
        drafts.append(await self._compose_step(
            step_number=3,
            facts=facts,
            mockup_url=mockup_url,
            template_name="final",
            variant_count=variant_count,
        ))

        return drafts

    async def _compose_step(
        self,
        step_number: int,
        facts: VerifiedFacts,
        mockup_url: str,
        template_name: str,
        variant_count: int,
    ) -> EmailDraft:
        """Compose a single sequence step with A/B variants."""
        # Generate A/B subject lines
        subject_variants = await self._generate_subjects(facts, variant_count)

        # Generate A/B openers
        opener_variants = await self._generate_openers(facts, variant_count)

        # Build the main body using first variant
        main_subject = subject_variants[0] if subject_variants else "Domanda per {business_name}"
        main_opener = opener_variants[0] if opener_variants else ""

        body_it = await self._generate_body(
            step_number=step_number,
            facts=facts,
            mockup_url=mockup_url,
            subject=main_subject,
            opener=main_opener,
            template_name=template_name,
        )

        # Generate English translation
        body_en = await self._translate_to_english(body_it)

        # Build QA report
        qa_report = self._build_qa_report(
            subject=main_subject,
            body_it=body_it,
            body_en=body_en,
            mockup_url=mockup_url,
        )

        # Assign A/B variant label based on step and subject variant
        variant_label = "A" if step_number == 1 else ("B" if step_number == 2 else "A")

        return EmailDraft(
            step_number=step_number,
            subject_it=main_subject,
            body_it=body_it,
            body_en=body_en,
            subject_variants=subject_variants,
            opener_variants=opener_variants,
            qa_report=qa_report,
            variant_label=variant_label,
        )

    async def _generate_subjects(self, facts: VerifiedFacts, count: int) -> List[str]:
        """Generate A/B subject line variants."""
        verified_fact = self._format_verified_fact(facts)
        prompt = get_prompt(
            "email_subject_ab",
            owner_name=facts.owner_name or "Gentile Titolare",
            business_name=facts.business_name,
            city=facts.city,
            verified_fact=verified_fact,
        )

        response = await self.gateway.generate(
            prompt=prompt,
            schema_name="email_subject",
            temperature=0.7,
        )

        try:
            data = json.loads(response.content)
            validator = LLMSchemaValidator.validate_email_subject(response.content)
            subjects = validator.subjects[:count]
            # Ensure length limits
            return [s[:self.max_subject_chars] for s in subjects]
        except Exception as e:
            logger.warning(f"Subject generation failed: {e}")
            # Fallback subjects
            return [
                f"Domanda per {facts.business_name}",
                f"Un'idea per {facts.business_name} a {facts.city}",
                f"Sito web per {facts.business_name}",
            ][:count]

    async def _generate_openers(self, facts: VerifiedFacts, count: int) -> List[str]:
        """Generate A/B opener variants."""
        verified_fact = self._format_verified_fact(facts)
        prompt = get_prompt(
            "email_opener_ab",
            owner_name=facts.owner_name or "Gentile Titolare",
            business_name=facts.business_name,
            city=facts.city,
            verified_fact=verified_fact,
        )

        response = await self.gateway.generate(
            prompt=prompt,
            schema_name="email_opener",
            temperature=0.7,
        )

        try:
            data = json.loads(response.content)
            validator = LLMSchemaValidator.validate_email_opener(response.content)
            return validator.openers[:count]
        except Exception as e:
            logger.warning(f"Opener generation failed: {e}")
            return [
                f"Gentile {facts.owner_name or 'Titolare'}, ho notato che {facts.business_name} ha {facts.review_count} recensioni su Google con {facts.google_rating} stelle. Complimenti.",
                f"Buongiorno, vedo che {facts.business_name} è molto apprezzato a {facts.city} (valutazione {facts.google_rating}/5). Le scrivo per un'idea.",
                f"Gentile {facts.owner_name or 'Titolare'}, la reputazione di {facts.business_name} su Google Maps è ottima ({facts.google_rating}★, {facts.review_count} recensioni).",
            ][:count]

    async def _generate_body(
        self,
        step_number: int,
        facts: VerifiedFacts,
        mockup_url: str,
        subject: str,
        opener: str,
        template_name: str,
    ) -> str:
        """Generate email body for a specific step."""
        verified_fact = self._format_verified_fact(facts)
        weakness = self._format_weakness(facts)

        # Build template-specific context
        if step_number == 1:
            context = "primo contatto: presentazione soft, nessun prezzo"
        elif step_number == 2:
            context = "follow-up a 4 giorni: ricordo gentile, valore aggiunto"
        else:
            context = "ultimo contatto a 10 giorni: chiusura soft, porta aperta"

        prompt = get_prompt(
            "email_body",
            business_name=facts.business_name,
            city=facts.city,
            owner_name=facts.owner_name or "Gentile Titolare",
            verified_fact=verified_fact,
            weakness_observation=weakness,
            mockup_url=mockup_url,
        )

        try:
            response = await self.gateway.generate(
                prompt=prompt,
                temperature=0.6,
                max_tokens=500,
            )

            # Extract body from response (format: Subject: ...\n\n[body]\n---\nHaris | DaimoArc)
            content = response.content.strip()

            # Check for errors in response
            if response.error:
                raise ValueError(f"LLM error: {response.error}")

            if "Subject:" in content:
                # Split by Subject: and take the body part
                parts = content.split("Subject:", 1)
                if len(parts) > 1:
                    body_part = parts[1].split("\n\n", 1)
                    if len(body_part) > 1:
                        content = body_part[1]

            # Remove signature if present
            if "Haris | DaimoArc" in content:
                content = content.split("Haris | DaimoArc")[0].strip()

            # Validate extracted body
            word_count = len(content.split())
            if word_count < 50 or word_count > 200:
                logger.warning(f"Body word count {word_count} out of expected range, using fallback")
                return self._fallback_body(step_number, facts, mockup_url, opener)

            # Check for unresolved placeholders or formatting issues
            if "Subject:" in content or "Body:" in content or "Draft:" in content:
                logger.warning("Extracted body contains formatting artifacts, using fallback")
                return self._fallback_body(step_number, facts, mockup_url, opener)

            return content.strip()
        except Exception as e:
            logger.warning(f"Body generation failed for step {step_number}: {e}")
            # Fallback body templates
            return self._fallback_body(step_number, facts, mockup_url, opener)

    def _fallback_body(
        self,
        step_number: int,
        facts: VerifiedFacts,
        mockup_url: str,
        opener: str,
    ) -> str:
        """Generate fallback email body when LLM is unavailable."""
        business = facts.business_name
        city = facts.city
        owner = facts.owner_name or "Titolare"
        verified = self._format_verified_fact(facts)
        weakness = self._format_weakness(facts)

        if step_number == 1:
            return f"""{opener}

{verified}. Ho notato che {weakness} e questo potrebbe farvi perdere clienti potenziali.

Ho preparato una proposta per modernizzare la vostra presenza online: {mockup_url}

Sarei felice di parlarne brevemente senza impegno per capire come possiamo aiutarvi a crescere ulteriormente.

Cordiali saluti,
Haris | DaimoArc"""
        elif step_number == 2:
            return f"""Gentile {owner},

Vi riscrivo perché credo che {business} possa beneficiare davvero di una presenza online più efficace, soprattutto considerando la vostra reputazione.

{verified}. Il punto critico rimane: {weakness}.

La mia proposta è ancora valida e potete visionarla qui: {mockup_url}

Se non è il momento giusto, nessun problema. Basta dirmelo e non vi disturberò più.

Cordiali saluti,
Haris | DaimoArc"""
        else:
            return f"""Gentile {owner},

Questo è il mio ultimo messaggio. Non voglio insistere oltre.

{verified}. Ho visto che {weakness} e penso che una soluzione semplice possa fare la differenza.

La proposta rimane qui: {mockup_url}

Se in futuro cambiate idea, sapete dove trovarmi. Buon lavoro.

Cordiali saluti,
Haris | DaimoArc"""

    async def _translate_to_english(self, italian_text: str) -> str:
        """Translate Italian email to English for dashboard review."""
        prompt = f"""Translate this Italian business email to English. Keep the professional tone, "Lei" formality as "you", and business context.

Italian:
{italian_text}

English translation:"""

        try:
            response = await self.gateway.generate(
                prompt=prompt,
                temperature=0.3,
                max_tokens=500,
            )
            return response.content.strip()
        except Exception as e:
            logger.warning(f"Translation failed: {e}")
            # Fallback: simple translation mapping
            return self._fallback_translate(italian_text)

    def _fallback_translate(self, italian_text: str) -> str:
        """Simple fallback translation for common Italian phrases."""
        # Simple replacements for common phrases
        replacements = {
            "Gentile": "Dear",
            "Cordiali saluti": "Best regards",
            "Saluti": "Regards",
            "Titolare": "Owner",
            "Vorrei": "I would like to",
            "Ho notato": "I noticed",
            "Ho preparato": "I have prepared",
            "Sarei felice": "I would be happy",
            "Vi riscrivo": "I am writing again",
            "Se non è": "If it's not",
            "Questo è il mio ultimo": "This is my last",
            "Non voglio insistere": "I don't want to insist",
            "La proposta rimane": "The proposal remains",
            "Se in futuro": "If in the future",
            "Sapete dove trovarmi": "You know where to find me",
            "senza impegno": "with no obligation",
        }
        result = italian_text
        for it, en in replacements.items():
            result = result.replace(it, en)
        return result + " [Machine translated]"

    def _format_verified_fact(self, facts: VerifiedFacts) -> str:
        """Format verified fact for personalization."""
        parts = []
        if facts.review_count and facts.google_rating:
            parts.append(f"{facts.review_count} recensioni Google con {facts.google_rating} stelle")
        if facts.maps_reviews and facts.maps_rating:
            parts.append(f"{facts.maps_reviews} recensioni Maps con {facts.maps_rating} stelle")
        if facts.website_status:
            parts.append(f"sito web: {facts.website_status}")
        return "; ".join(parts) if parts else "presenza online verificata"

    def _format_weakness(self, facts: VerifiedFacts) -> str:
        """Format weakness observation for email."""
        if not facts.website_weaknesses:
            return "il sito potrebbe essere migliorato per convertire più clienti"

        weaknesses = facts.website_weaknesses[:2]  # Max 2
        return "il sito " + " e ".join(weaknesses)

    def _build_qa_report(
        self,
        subject: str,
        body_it: str,
        body_en: str,
        mockup_url: str,
    ) -> Dict[str, Any]:
        """Build QA report for the composed email."""
        word_count = len(body_it.split())
        subject_len = len(subject)

        issues = []
        if subject_len > self.max_subject_chars:
            issues.append(f"Subject too long: {subject_len} chars (max {self.max_subject_chars})")
        if word_count < self.min_body_words:
            issues.append(f"Body too short: {word_count} words (min {self.min_body_words})")
        if word_count > self.max_body_words:
            issues.append(f"Body too long: {word_count} words (max {self.max_body_words})")
        if "{" in body_it or "}" in body_it:
            issues.append("Unresolved placeholders found in body")
        if body_it.lower().count("http") > 1:
            issues.append("Multiple links found in body")
        if "daimoarc.com" not in mockup_url:
            issues.append("Mockup URL not on daimoarc.com domain")

        return {
            "subject_length": subject_len,
            "body_word_count": word_count,
            "mockup_url": mockup_url,
            "has_unsubscribe_footer": True,  # Will be added by sender
            "issues": issues,
            "passed": len(issues) == 0,
        }


# Convenience function
async def compose_email_sequence(
    facts: VerifiedFacts,
    mockup_slug: str,
    campaign_id: str,
    variant_count: int = 2,
) -> List[EmailDraft]:
    """Compose a full 3-step email sequence using mockup slug."""
    mockup_base_url = await get_mockup_base_url()
    mockup_url = f"{mockup_base_url}/p/{mockup_slug}"
    composer = EmailComposer()
    return await composer.compose_sequence(facts, mockup_url, campaign_id, variant_count)