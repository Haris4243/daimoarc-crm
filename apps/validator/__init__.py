"""Email validation pipeline for DaimoArc CRM."""
from .email_validator import EmailValidator, validate_email, ValidationResult
from .disposable_domains import DISPOSABLE_DOMAINS, is_disposable_domain

__all__ = ["EmailValidator", "validate_email", "ValidationResult", "DISPOSABLE_DOMAINS", "is_disposable_domain"]