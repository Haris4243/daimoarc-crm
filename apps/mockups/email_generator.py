"""Email template generator for cold outreach using approved mockups."""
from typing import Dict, Any, Optional
from dataclasses import dataclass

from apps.mockups.templates import get_email_template


@dataclass
class EmailContext:
    """Context variables for email templates."""
    owner_name: str
    business_name: str
    city: str
    your_name: str
    portfolio_link: str
    service_purpose: str = "get more customers online"
    example: str = "similar businesses in your area"


def generate_introduction_email(context: EmailContext) -> str:
    """Generate introduction cold email."""
    template = get_email_template("introduction")
    return template.format(
        owner_name=context.owner_name,
        business_name=context.business_name,
        city=context.city,
        your_name=context.your_name,
        portfolio_link=context.portfolio_link,
        service_purpose=context.service_purpose,
        example=context.example,
    )


def generate_follow_up_email(context: EmailContext) -> str:
    """Generate follow-up email."""
    template = get_email_template("follow_up")
    return template.format(
        owner_name=context.owner_name,
        business_name=context.business_name,
        city=context.city,
        your_name=context.your_name,
        portfolio_link=context.portfolio_link,
        service_purpose=context.service_purpose,
        example=context.example,
    )


def generate_portfolio_email(context: EmailContext) -> str:
    """Generate portfolio email with mockup link."""
    template = get_email_template("portfolio")
    return template.format(
        owner_name=context.owner_name,
        business_name=context.business_name,
        city=context.city,
        your_name=context.your_name,
        portfolio_link=context.portfolio_link,
        service_purpose=context.service_purpose,
        example=context.example,
    )


def generate_email_from_mockup(
    template_name: str,
    business_name: str,
    city: str,
    owner_name: str,
    your_name: str,
    mockup_public_url: str,
    service_purpose: str = "get more customers online",
    example: str = "similar businesses in your area",
) -> str:
    """Generate cold email using an approved mockup as portfolio link."""
    context = EmailContext(
        owner_name=owner_name or "there",
        business_name=business_name,
        city=city,
        your_name=your_name,
        portfolio_link=mockup_public_url,
        service_purpose=service_purpose,
        example=example,
    )

    if template_name == "introduction":
        return generate_introduction_email(context)
    elif template_name == "follow_up":
        return generate_follow_up_email(context)
    elif template_name == "portfolio":
        return generate_portfolio_email(context)
    else:
        # Default to introduction
        return generate_introduction_email(context)


def parse_email_template(email_content: str) -> Dict[str, str]:
    """Parse email template into subject and body."""
    lines = email_content.strip().split('\n')
    subject = ""
    body_lines = []

    for i, line in enumerate(lines):
        if line.startswith("Subject:"):
            subject = line[8:].strip()
            body_lines = lines[i+1:]
            break

    body = '\n'.join(body_lines).strip()
    return {"subject": subject, "body": body}


def generate_email_html(subject: str, body: str, mockup_url: str = "") -> str:
    """Generate HTML version of email."""
    body_html = body.replace('\n', '<br>\n')
    if mockup_url:
        body_html += f'<br><br><p><a href="{mockup_url}" style="color: #0ea5e9; font-weight: 600;">View your personalized mockup →</a></p>'

    return f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
</head>
<body style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; line-height: 1.6; color: #1e293b; max-width: 600px; margin: 0 auto; padding: 20px;">
    <div style="background: #f8fafc; border-radius: 8px; padding: 30px;">
        <h1 style="color: #1e293b; font-size: 1.5rem; margin-bottom: 1.5rem;">{subject}</h1>
        <div style="white-space: pre-wrap;">{body_html}</div>
        <hr style="border: none; border-top: 1px solid #e2e8f0; margin: 2rem 0;">
        <p style="color: #64748b; font-size: 0.875rem; margin: 0;">Sent from DaimoArc CRM</p>
    </div>
</body>
</html>"""