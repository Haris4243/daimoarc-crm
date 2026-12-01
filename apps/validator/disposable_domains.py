"""List of disposable email domains for validation."""
from typing import Set

# Common disposable email domains (freemium email services)
DISPOSABLE_DOMAINS: Set[str] = {
    # Generic disposable
    "tempmail.com", "tempmail.org", "temp-mail.org", "temp-mail.org",
    "10minutemail.com", "10minutemail.org", "10minuteemail.com",
    "guerrillamail.com", "guerrillamail.org", "guerrillamail.net",
    "mailinator.com", "mailinator.net", "mailinator.fr",
    "yopmail.com", "yopmail.net", "yopmail.fr", "yopmail.de",
    "trashmail.com", "trashmail.de", "trashmail.fr",
    "fakeemail.com", "fake-mail.org", "emailFake.com",

    # Italian freemail providers
    "libero.it", "virgilio.it", "gmail.it", "outlook.it", "hotmail.it",
    "yahoo.it", "inbox.it", "email.it", "tiscali.it", "libero.it",
    "email.it", "superforex.it", "post.it", "webmail.it",
    "inwind.it", "wind.it", "vodafone.it", "tim.it",

    # Common throwaway domains
    "maildrop.cc", "maildrop.co", "maildrop.me", "dispostable.com",
    "tempail.com", "temp-mail.net", "temp-mail.co", "mytemp.email",
    "throwaway.email", "throwawaymail.com", "getnada.com",
    "nada.app", "nada.page", "shammail.com", "spamgaurd.com",

    # Email service domains to exclude
    "googlemail.com", "google.com", "yahoo.com", "outlook.com",
    "hotmail.com", "live.com", "aol.com", "icloud.com",

    # Role-based detection - these are often business emails but could be generic
    # Listed separately since some might be valid role emails on business domains
}


# Role-based prefixes that indicate generic emails
ROLE_PREFIXES = [
    "info", "contact", "support", "admin", "sales", "billing", "help",
    "service", "hello", "team", "office", "email", "webmaster", "marketing"
]


# PEC (Certified Email) domains - these should be stored but never used for outreach
PEC_DOMAINS = {
    "pec.it", "legalmail.it", "smartpec.it", "posta-certificata.it",
    "emailcertificata.it", "fatturapa.gov.it"
}


def is_disposable_domain(domain: str) -> bool:
    """Check if a domain is a disposable email provider."""
    return domain.lower() in DISPOSABLE_DOMAINS


def is_role_email(email: str) -> bool:
    """Check if email is a role-based (generic) address."""
    local_part = email.split('@')[0].lower() if '@' in email else ''
    return any(local_part.startswith(prefix) for prefix in ROLE_PREFIXES)


def should_skip_outreach(email: str) -> tuple[bool, str]:
    """
    Determine if email should be skipped for outreach.

    Returns:
        (should_skip, reason)
    """
    if '@' not in email:
        return True, "invalid_format"

    domain = email.split('@')[1].lower()

    if is_disposable_domain(domain):
        return True, "disposable_domain"

    if domain in PEC_DOMAINS:
        return True, "pec_domain"

    return False, ""