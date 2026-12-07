"""QA gate for email validation before sending."""
import re
import logging
from typing import Dict, Any, List, Optional, Set
from dataclasses import dataclass
from datetime import datetime, date

logger = logging.getLogger(__name__)


@dataclass
class QAResult:
    """Result of QA validation."""
    passed: bool
    issues: List[str]
    warnings: List[str]
    details: Dict[str, Any]


class QAGate:
    """Validates emails before sending."""

    # Italian spam trigger words (blocklist)
    SPAM_TRIGGERS = {
        "gratis", "gratuito", "offerta", "promozione", "sconto", "prezzo",
        "vendi", "compra", "acquista", "ordina", "clicca", "clicca qui",
        "guadagna", "soldi", "euro", "€", "$", "$$", "€€",
        "urgente", "immediato", "adesso", "subito", "ora",
        "garantito", "sicuro", "nessun rischio", "prova gratis",
        "limitato", "ultima occasione", "scade", "offerta limitata",
        "vincitore", "congratulazioni", "premio", "regalo",
        "investimento", "rendimento", "profitto", "business opportunity",
        "lavora da casa", "guadagna online", "sistema", "metodo",
        "segreto", "trucco", "hack", "scopri come",
    }

    # Excessive punctuation patterns
    EXCESSIVE_EXCLAMATION = re.compile(r'!{2,}')
    EXCESSIVE_CAPS = re.compile(r'\b[A-Z]{4,}\b')

    def __init__(
        self,
        max_subject_chars: int = 60,
        min_body_words: int = 80,
        max_body_words: int = 130,
        allowed_domains: Optional[List[str]] = None,
        custom_spam_words: Optional[Set[str]] = None,
    ):
        self.max_subject_chars = max_subject_chars
        self.min_body_words = min_body_words
        self.max_body_words = max_body_words
        self.allowed_domains = allowed_domains or ["daimoarc.com"]
        self.spam_words = self.SPAM_TRIGGERS.copy()
        if custom_spam_words:
            self.spam_words.update(custom_spam_words)

    def validate(
        self,
        subject: str,
        body_it: str,
        body_en: str,
        mockup_url: str,
        recipient_email: str,
        company_status: str,
        suppression_check: bool = True,
        sent_today_subjects: Optional[List[str]] = None,
    ) -> QAResult:
        """
        Run full QA validation on an email.

        Args:
            subject: Email subject line
            body_it: Italian body text
            body_en: English translation
            mockup_url: Mockup link URL
            recipient_email: Recipient email address
            company_status: Current company status
            suppression_check: Whether to check suppression list (done by caller)
            sent_today_subjects: List of subjects sent today (for duplicate check)

        Returns:
            QAResult with pass/fail and details
        """
        issues = []
        warnings = []

        # 1. Language check - basic Italian detection
        if not self._is_likely_italian(body_it):
            warnings.append("Body may not be Italian")

        # 2. No unresolved placeholders
        if "{" in body_it and "}" in body_it:
            # Check for common placeholder patterns
            placeholders = re.findall(r'\{[^}]+\}', body_it)
            for ph in placeholders:
                if ph not in ["{business_name}", "{city}", "{owner_name}", "{mockup_url}"]:
                    issues.append(f"Unresolved placeholder: {ph}")

        # 3. Length limits
        if len(subject) > self.max_subject_chars:
            issues.append(f"Subject too long: {len(subject)} chars (max {self.max_subject_chars})")

        word_count = len(body_it.split())
        if word_count < self.min_body_words:
            issues.append(f"Body too short: {word_count} words (min {self.min_body_words})")
        elif word_count > self.max_body_words:
            issues.append(f"Body too long: {word_count} words (max {self.max_body_words})")

        # 4. Exactly one content link (mockup URL) - must be daimoarc.com
        links = re.findall(r'https?://[^\s]+', body_it)
        daimoarc_links = [l for l in links if any(d in l for d in self.allowed_domains)]
        other_links = [l for l in links if l not in daimoarc_links]

        if len(daimoarc_links) != 1:
            issues.append(f"Expected exactly 1 daimoarc.com link, found {len(daimoarc_links)}")
        if other_links:
            issues.append(f"Unauthorized links found: {other_links}")

        # 5. Spam trigger words
        spam_found = self._check_spam_triggers(body_it.lower())
        if spam_found:
            issues.append(f"Spam trigger words detected: {', '.join(spam_found)}")

        # 6. No ALL CAPS / excessive exclamation
        if self.EXCESSIVE_CAPS.search(body_it):
            issues.append("Excessive ALL CAPS words detected")
        if self.EXCESSIVE_EXCLAMATION.search(body_it):
            issues.append("Excessive exclamation marks detected")

        # 7. Subject not duplicated today
        if sent_today_subjects and subject in sent_today_subjects:
            issues.append("Subject already used today")

        # 8. Recipient not in suppression list (checked by caller, but we note)
        if suppression_check:
            # This is a placeholder - actual check done by sender
            pass

        # 9. Company status eligible
        eligible_statuses = ["mockup_approved", "mockup_ready", "queued"]
        if company_status not in eligible_statuses:
            issues.append(f"Company status '{company_status}' not eligible for outreach")

        # Warnings (non-blocking)
        if word_count > self.max_body_words * 0.9:
            warnings.append(f"Body approaching max length: {word_count}/{self.max_body_words} words")
        if len(subject) > self.max_subject_chars * 0.9:
            warnings.append(f"Subject approaching max length: {len(subject)}/{self.max_subject_chars} chars")

        # Check mockup URL format
        if mockup_url and not any(d in mockup_url for d in self.allowed_domains):
            warnings.append("Mockup URL not on expected domain")

        return QAResult(
            passed=len(issues) == 0,
            issues=issues,
            warnings=warnings,
            details={
                "subject_length": len(subject),
                "body_word_count": word_count,
                "link_count": len(links),
                "daimoarc_link_count": len(daimoarc_links),
                "spam_triggers_found": spam_found,
                "company_status": company_status,
                "recipient": recipient_email,
                "mockup_url": mockup_url,
            },
        )

    def _is_likely_italian(self, text: str) -> bool:
        """Basic check if text is likely Italian."""
        # Common Italian words
        italian_indicators = {
            "il", "la", "lo", "gli", "le", "un", "una", "uno", "dei", "delle", "degli",
            "di", "da", "in", "con", "su", "per", "tra", "fra", "a", "e", "o", "ma",
            "che", "chi", "cui", "dove", "quando", "come", "perché", "anche", "già",
            "ancora", "sempre", "mai", "più", "meno", "molto", "poco", "tutto", "nulla",
            "questo", "quello", "essere", "avere", "fare", "dire", "vedere", "sapere",
            "potere", "dovere", "volere", "andare", "venire", "stare", "dare", "prendere",
            "gentile", "cordiali", "saluti", "prego", "grazie", "scusi", "per favore",
            "sarebbe", "potrebbe", "vorrei", "desidera", "interessato", "disponibile",
        }

        words = set(text.lower().split())
        italian_count = len(words & italian_indicators)
        total_words = len(words)

        if total_words == 0:
            return False

        return (italian_count / total_words) > 0.15  # At least 15% Italian words

    def _check_spam_triggers(self, text: str) -> List[str]:
        """Check for spam trigger words."""
        found = []
        words = set(re.findall(r'\b\w+\b', text))
        for word in self.spam_words:
            if word in text:
                found.append(word)
        return found


def validate_email_qa(
    subject: str,
    body_it: str,
    body_en: str,
    mockup_url: str,
    recipient_email: str,
    company_status: str,
    sent_today_subjects: Optional[List[str]] = None,
) -> QAResult:
    """Convenience function for QA validation."""
    gate = QAGate()
    return gate.validate(
        subject=subject,
        body_it=body_it,
        body_en=body_en,
        mockup_url=mockup_url,
        recipient_email=recipient_email,
        company_status=company_status,
        sent_today_subjects=sent_today_subjects,
    )