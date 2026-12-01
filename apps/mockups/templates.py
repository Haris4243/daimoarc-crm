"""Mockup templates for different business types."""
from typing import Dict, Any, Optional
from dataclasses import dataclass


# Template definitions for different niches
TEMPLATES = {
    "trades": {
        "name": "Trades Template",
        "description": "Modern, professional template for plumbers, electricians, carpenters",
        "colors": {
            "primary": "#0ea5e9",
            "secondary": "#64748b",
            "accent": "#f59e0b"
        },
        "layout": "single-column",
        "sections": ["hero", "services", "testimonials", "contact"],
        "phone_first": True
    },
    "beauty": {
        "name": "Beauty Template",
        "description": "Elegant, spa-like template for hairdressers, salons, spas",
        "colors": {
            "primary": "#ec4899",
            "secondary": "#64748b",
            "accent": "#f3f4f6"
        },
        "layout": "two-column",
        "sections": ["hero", "gallery", "services", "testimonials", "contact"],
        "phone_first": True
    },
    "restaurant": {
        "name": "Restaurant Template",
        "description": "Warm, inviting template for restaurants, pizzerias",
        "colors": {
            "primary": "#f97316",
            "secondary": "#64748b",
            "accent": "#f3f4f6"
        },
        "layout": "single-column",
        "sections": ["hero", "menu", "gallery", "reservation", "contact"],
        "phone_first": True
    },
    "shop": {
        "name": "Retail Template",
        "description": "Modern e-commerce style template for retail shops",
        "colors": {
            "primary": "#8b5cf6",
            "secondary": "#64748b",
            "accent": "#10b981"
        },
        "layout": "grid",
        "sections": ["hero", "products", "about", "contact"],
        "phone_first": True
    },
    "clinic": {
        "name": "Clinic Template",
        "description": "Professional medical template for dentists, clinics",
        "colors": {
            "primary": "#059669",
            "secondary": "#64748b",
            "accent": "#f3f4f6"
        },
        "layout": "single-column",
        "sections": ["hero", "services", "doctors", "testimonials", "contact"],
        "phone_first": False
    }
}


def get_template(niche: str) -> Dict[str, Any]:
    """Get template config for a niche, or default trades template."""
    return TEMPLATES.get(niche, TEMPLATES["trades"])


def list_templates() -> list:
    """List all available templates."""
    return [
        {"key": key, "name": val["name"], "description": val["description"]}
        for key, val in TEMPLATES.items()
    ]


# Email template for cold outreach
EMAIL_TEMPLATES = {
    "introduction": """
Subject: Hi {owner_name}, quick question about {business_name}

Hi {owner_name},

I noticed {business_name} doesn't have a proper website - just wanted to check if you're happy with the current online presence?

We specialize in helping Italian businesses {service_purpose} and have helped companies like {example} increase their leads by 30%.

Happy to jump on a quick 10-min call if you're interested in exploring options.

Best,
{your_name}
""",
    "follow_up": """
Subject: Quick follow-up on website options

Hi {owner_name},

Just circling back on my previous email about {business_name}'s online presence.

Many businesses in {city} don't realize their website potential - typically 40% more leads from proper SEO and mobile optimization.

Would a 10-min call work this week?

Best,
{your_name}
""",
    "portfolio": """
Subject: {your_name} - Portfolio for {business_name}

Hi {owner_name},

I've put together a mockup of what {business_name} could look like. It's minimal investment with immediate impact.

{portfolio_link}

Would love your thoughts - happy to discuss anytime.

Best,
{your_name}
"""
}


def get_email_template(template_name: str) -> str:
    """Get email template by name."""
    return EMAIL_TEMPLATES.get(template_name, EMAIL_TEMPLATES["introduction"])