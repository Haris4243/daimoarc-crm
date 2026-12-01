"""Mockup generation service for DaimoArc CRM."""
from .generator import MockupGenerator, generate_mockup
from .templates import get_template, list_templates
from .models import MockupVariant, MockupApproval
from .email_generator import (
    generate_email_from_mockup,
    generate_introduction_email,
    generate_follow_up_email,
    generate_portfolio_email,
    parse_email_template,
    generate_email_html,
)

__all__ = [
    "MockupGenerator",
    "generate_mockup",
    "get_template",
    "list_templates",
    "MockupVariant",
    "MockupApproval",
    "generate_email_from_mockup",
    "generate_introduction_email",
    "generate_follow_up_email",
    "generate_portfolio_email",
    "parse_email_template",
    "generate_email_html",
]