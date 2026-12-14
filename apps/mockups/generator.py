"""Mockup generator service."""
import os
import json
import uuid
import shutil
import logging
from datetime import datetime, timedelta
from typing import Optional, Dict, Any, List
from dataclasses import dataclass, field
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from apps.api.models import Company, Mockup as MockupModel, MockupVariant as MockupVariantModel
from apps.api import database as db_module
from apps.api.settings_sync import get_mockup_base_url

logger = logging.getLogger(__name__)

# Storage path for generated mockups - used by static_server.py
# Local dev: ./static/mockups, Production: /var/lib/daimo/static/mockups or similar
MOCKUP_STORAGE_PATH = os.getenv("MOCKUP_STORAGE_PATH", "static/mockups")
TEMPLATE_ASSETS_PATH = "apps/mockups/template_assets"


@dataclass
class MockupResult:
    """Result of mockup generation."""
    mockup_id: str
    company_id: str
    html_path: str
    status: str
    expires_at: datetime
    size_kb: float


class MockupGenerator:
    """Generates website mockups for leads using Jinja2 templates."""

    def __init__(self, storage_path: str = MOCKUP_STORAGE_PATH, template_path: str = TEMPLATE_ASSETS_PATH):
        self.storage_path = Path(storage_path)
        self.template_path = Path(template_path)
        self.storage_path.mkdir(parents=True, exist_ok=True)

        # Initialize Jinja2 environment
        self.jinja_env = Environment(
            loader=FileSystemLoader(str(self.template_path)),
            autoescape=select_autoescape(['html', 'xml']),
            trim_blocks=True,
            lstrip_blocks=True,
        )

        # Template configuration mapping
        self.template_configs = {
            "trades": {
                "name": "Trades Template",
                "description": "Modern, professional template for plumbers, electricians, carpenters",
                "colors": {"primary": "#0ea5e9", "secondary": "#64748b", "accent": "#f59e0b"},
                "layout": "single-column",
                "sections": ["hero", "services", "testimonials", "contact"],
                "phone_first": True,
            },
            "beauty": {
                "name": "Beauty Template",
                "description": "Elegant, spa-like template for hairdressers, salons, spas",
                "colors": {"primary": "#ec4899", "secondary": "#64748b", "accent": "#f3f4f6"},
                "layout": "two-column",
                "sections": ["hero", "gallery", "services", "testimonials", "contact"],
                "phone_first": True,
            },
            "restaurant": {
                "name": "Restaurant Template",
                "description": "Warm, inviting template for restaurants, pizzerias",
                "colors": {"primary": "#f97316", "secondary": "#64748b", "accent": "#fef3c7"},
                "layout": "single-column",
                "sections": ["hero", "menu", "gallery", "reservation", "contact"],
                "phone_first": True,
            },
            "shop": {
                "name": "Retail Template",
                "description": "Modern e-commerce style template for retail shops",
                "colors": {"primary": "#8b5cf6", "secondary": "#64748b", "accent": "#10b981"},
                "layout": "grid",
                "sections": ["hero", "products", "about", "contact"],
                "phone_first": True,
            },
            "clinic": {
                "name": "Clinic Template",
                "description": "Professional medical template for dentists, clinics",
                "colors": {"primary": "#059669", "secondary": "#64748b", "accent": "#f3f4f6"},
                "layout": "single-column",
                "sections": ["hero", "services", "doctors", "testimonials", "contact"],
                "phone_first": False,
            }
        }

    def get_template_config(self, niche: str) -> Dict[str, Any]:
        """Get template config for a niche, or default trades template."""
        return self.template_configs.get(niche, self.template_configs["trades"])

    def list_templates(self) -> List[Dict[str, Any]]:
        """List all available templates."""
        return [
            {"key": key, "name": val["name"], "description": val["description"]}
            for key, val in self.template_configs.items()
        ]

    async def generate_for_lead(
        self,
        company_id: str,
        template_niche: Optional[str] = None,
        variant_count: int = 1,
        customizations: Optional[Dict[str, Any]] = None
    ) -> MockupResult:
        """Generate a mockup (and optional variants) for a company."""
        async with db_module.async_session_maker() as db:
            company = await db.get(Company, company_id)
            if not company:
                raise ValueError(f"Company {company_id} not found")

            # Determine template niche
            niche = template_niche or (company.niche.value if company.niche else "trades")
            template_config = self.get_template_config(niche)

            # Create mockup directory
            slug = f"{uuid.uuid4().hex[:8]}-{company.business_name.lower().replace(' ', '-').replace("'", '')}"
            mockup_dir = self.storage_path / slug
            mockup_dir.mkdir(parents=True, exist_ok=True)

            # Generate HTML content
            html_content = await self._render_mockup(company, template_config, customizations, slug=slug)

            # Save main mockup file
            main_html_path = mockup_dir / "index.html"
            with open(main_html_path, 'w', encoding='utf-8') as f:
                f.write(html_content)

            # Copy template assets (CSS would go here if we had separate files)
            # For now, CSS is inlined in the template

            size_kb = main_html_path.stat().st_size / 1024

            # Create mockup record
            expires_at = datetime.utcnow() + timedelta(days=30)

            mockup = MockupModel(
                company_id=company_id,
                slug=slug,
                niche_template=niche,
                html_path=str(main_html_path.relative_to(self.storage_path)),
                expires_at=expires_at,
                status="active"
            )

            db.add(mockup)
            await db.flush()

            # Generate variants if requested
            if variant_count > 1:
                variants = await self._generate_variants(company, template_config, mockup.mockup_id, variant_count - 1, mockup_dir, slug)
                for variant in variants:
                    db.add(variant)

            await db.commit()

            logger.info(f"Generated mockup {mockup.mockup_id} for {company_id} with {variant_count} variant(s)")

            return MockupResult(
                mockup_id=mockup.mockup_id,
                company_id=company_id,
                html_path=str(main_html_path.relative_to(self.storage_path)),
                status="active",
                expires_at=expires_at,
                size_kb=size_kb
            )

    async def _render_mockup(
        self,
        company: Company,
        template_config: Dict[str, Any],
        customizations: Optional[Dict[str, Any]] = None,
        edit_mode: bool = False,
        edit_url: str = "",
        preview_url: str = "",
        slug: str = ""
    ) -> str:
        """Render HTML mockup from Jinja2 template."""
        niche = template_config.get("name", "trades").lower().replace(" template", "").replace(" ", "_")

        # Load the niche template
        try:
            template = self.jinja_env.get_template(f"{niche}/template.html")
        except Exception as e:
            logger.warning(f"Template for niche '{niche}' not found, using trades: {e}")
            template = self.jinja_env.get_template("trades/template.html")

        # Prepare context
        colors = template_config.get("colors", self.template_configs["trades"]["colors"])
        customizations = customizations or {}

        # Extract LLM copy from customizations
        llm_copy = customizations.get("llm_copy") if customizations else None

        # If LLM copy provided, use it for hero_title, hero_subtitle, services, testimonials, cta
        if llm_copy:
            hero_subtitle = llm_copy.get("hero_subtitle", "")
            # Extract services list from LLM output
            services_list = [s.get("title", "") for s in llm_copy.get("services", [])]
            # Prepare testimonials data for template
            testimonials_data = []
            for t in llm_copy.get("testimonials", []):
                testimonials_data.append({
                    "text": t.get("text", t.get("review", "")),
                    "author": t.get("name", t.get("author", "")),
                    "location": t.get("city", t.get("location", ""))
                })
        else:
            hero_subtitle = customizations.get("hero_subtitle", "")
            services_list = customizations.get("services_list", template_config.get("sections", []))
            testimonials_data = []

        # Get preview URL from settings if not provided
        if not preview_url and slug:
            mockup_base_url = await get_mockup_base_url()
            preview_url = f"{mockup_base_url}/p/{slug}"

        context = {
            # Company data
            "business_name": company.business_name or "Your Business",
            "city": company.city or "Your City",
            "province": company.province or "",
            "region": company.region or "",
            "phone_e164": company.phone_e164 or "",
            "email": customizations.get("email", ""),
            "address": company.address or "",
            "website_url": company.website_url or "",
            "niche_label": template_config.get("name", "Trades Template"),

            # Colors
            "primary_color": customizations.get("primary_color", colors.get("primary", "#0ea5e9")),
            "primary_dark": customizations.get("primary_dark", colors.get("primary", "#0ea5e9")),
            "secondary_color": customizations.get("secondary_color", colors.get("secondary", "#64748b")),
            "accent_color": customizations.get("accent_color", colors.get("accent", "#f59e0b")),

            # LLM-generated content
            "hero_subtitle": hero_subtitle,
            "services_data": llm_copy.get("services", []) if llm_copy else [],
            "testimonials_data": testimonials_data,
            "cta_text": llm_copy.get("cta", "Richiedi il tuo preventivo gratuito") if llm_copy else "",

            # Template config
            "services_list": services_list,
            "footer_tagline": customizations.get("footer_tagline", ""),

            # Meta
            "slug": customizations.get("slug", slug),
            "current_year": datetime.utcnow().year,
            "meta_description": customizations.get("meta_description", f"Professional services in {company.city or 'your city'}"),

            # Edit mode
            "edit_mode": edit_mode,
            "edit_url": edit_url,
            "preview_url": preview_url,
        }

        return template.render(**context)

    async def _generate_variants(
        self,
        company: Company,
        template_config: Dict[str, Any],
        mockup_id: str,
        variant_count: int,
        mockup_dir: Path,
        slug: str
    ) -> List[MockupVariantModel]:
        """Generate A/B test variants with different hero copy, colors, or layouts."""
        variants = []
        variant_names = ['B', 'C', 'D', 'E']  # A is the base

        # Variant configurations - each variant gets different modifications
        variant_configs = [
            {
                "name": "Hero Copy Variant",
                "changes": {
                    "hero_subtitle": "Your trusted local experts since 2010",
                    "primary_color": self._shift_color(template_config["colors"]["primary"], 30),
                }
            },
            {
                "name": "Color Scheme Variant",
                "changes": {
                    "primary_color": self._shift_color(template_config["colors"]["primary"], -30),
                    "accent_color": self._shift_color(template_config["colors"]["accent"], 45),
                }
            },
            {
                "name": "CTA Focus Variant",
                "changes": {
                    "hero_subtitle": "Get your free quote today - no obligation",
                    "footer_tagline": "Professional service, fair prices, guaranteed satisfaction.",
                }
            },
            {
                "name": "Minimal Variant",
                "changes": {
                    "hero_subtitle": "Quality work. Fair prices. Done right.",
                }
            }
        ]

        for i in range(min(variant_count, len(variant_configs))):
            variant_name = variant_names[i]
            variant_config = variant_configs[i]

            # Merge base config with variant changes
            variant_customizations = {**variant_config["changes"]}

            # Render variant HTML
            variant_html = await self._render_mockup(
                company,
                template_config,
                customizations=variant_customizations,
                slug=slug
            )

            # Save variant file
            variant_filename = f"variant_{variant_name.lower()}.html"
            variant_path = mockup_dir / variant_filename
            with open(variant_path, 'w', encoding='utf-8') as f:
                f.write(variant_html)

            # Create variant record
            variant = MockupVariantModel(
                mockup_id=mockup_id,
                name=variant_name,
                html_path=str(variant_path.relative_to(self.storage_path)),
                changes_json=variant_config["changes"],
                is_winner=False
            )
            variants.append(variant)

        return variants

    def _shift_color(self, hex_color: str, degrees: int) -> str:
        """Shift hue of a hex color by degrees (simplified)."""
        # Simple implementation - in production use a proper color library
        hex_color = hex_color.lstrip('#')
        if len(hex_color) != 6:
            return hex_color
        # This is a very simplified hue shift - just return original for now
        # A real implementation would use colorsys
        return f"#{hex_color}"

    async def update_mockup(
        self,
        mockup_id: str,
        customizations: Dict[str, Any]
    ) -> Optional[MockupResult]:
        """Update an existing mockup with new customizations."""
        async with db_module.async_session_maker() as db:
            from sqlalchemy import select
            result = await db.execute(select(MockupModel).where(MockupModel.mockup_id == mockup_id))
            mockup = result.scalar_one_or_none()

            if not mockup:
                return None

            # Get company
            company = await db.get(Company, mockup.company_id)
            if not company:
                return None

            template_config = self.get_template_config(mockup.niche_template)

            # Re-render with customizations
            html_content = await self._render_mockup(company, template_config, customizations, slug=mockup.slug)

            # Save updated file
            mockup_dir = self.storage_path / mockup.slug
            main_html_path = mockup_dir / "index.html"
            with open(main_html_path, 'w', encoding='utf-8') as f:
                f.write(html_content)

            mockup.updated_at = datetime.utcnow()
            await db.commit()

            size_kb = main_html_path.stat().st_size / 1024

            return MockupResult(
                mockup_id=mockup.mockup_id,
                company_id=mockup.company_id,
                html_path=mockup.html_path,
                status=mockup.status,
                expires_at=mockup.expires_at,
                size_kb=size_kb
            )


async def generate_mockup(
    company_id: str,
    template_niche: Optional[str] = None,
    variant_count: int = 1,
    customizations: Optional[Dict[str, Any]] = None
) -> MockupResult:
    """Convenience function to generate a mockup."""
    generator = MockupGenerator()
    return await generator.generate_for_lead(company_id, template_niche, variant_count, customizations)