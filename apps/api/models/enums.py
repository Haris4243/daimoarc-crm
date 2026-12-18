"""Enumeration types for DaimoArc CRM."""
from enum import Enum


class CompanyStatus(str, Enum):
    """Company lifecycle status."""
    NEW = "new"
    ENRICHED = "enriched"
    AUDITED = "audited"
    QUALIFIED = "qualified"
    VALIDATED = "validated"
    MOCKUP_READY = "mockup_ready"
    QUEUED = "queued"
    CONTACTED = "contacted"
    REPLIED = "replied"
    INTERESTED = "interested"
    CALL_SCHEDULED = "call_scheduled"
    PROPOSAL_SENT = "proposal_sent"
    WON = "won"
    LOST = "lost"

    # Side states
    MOCKUP_APPROVED = "mockup_approved"
    PARKED = "parked"
    REJECTED = "rejected"
    NO_EMAIL_PARKED = "no_email_parked"
    INVALID = "invalid"
    BOUNCED = "bounced"
    UNSUBSCRIBED = "unsubscribed"
    DO_NOT_CONTACT = "do_not_contact"
    NURTURE = "nurture"
    ARCHIVED = "archived"


class Niche(str, Enum):
    """Primary business niches."""
    PLUMBING = "plumbing"
    ELECTRICAL = "electrical"
    PAINTING = "painting"
    BLACKSMITH = "blacksmith"
    GARDENING = "gardening"
    CLEANING = "cleaning"
    CARPENTRY = "carpentry"
    HVAC = "hvac"
    HAIRDRESSER = "hairdresser"
    BARBER = "barber"
    BEAUTY_CENTER = "beauty_center"
    SPA = "spa"
    GYM = "gym"
    YOGA_PILATES = "yoga_pilates"
    RESTAURANT = "restaurant"
    PIZZERIA = "pizzeria"
    TRATTORIA = "trattoria"
    RETAIL = "retail"
    DENTIST = "dentist"
    MEDICAL_CLINIC = "medical_clinic"


class SubNiche(str, Enum):
    """Sub-niches for more specific categorization."""
    IDRAULICO = "idraulico"
    ELETTRICISTA = "elettricista"
    IMBIANCHINO = "imbianchino"
    FABBROSO = "fabbro"
    GIARDINIERE = "giardiniere"
    PULIZIE = "impresa_di_pulizie"
    FALEGNAME = "falegname"
    CLIMATIZZAZIONE = "climatizzazione"
    PARRUCCHIERE = "parrucchiere"
    BARBIERE = "barbiere"
    ESTETISTA = "estetista"
    NAIL = "nail"
    CENTRO_BENESSERE = "centro_benessere"
    PALLESTRA = "palestra"
    YOGA = "yoga"
    PILATES = "pilates"
    RISTORANTE = "ristorante"
    PIZZERIA = "pizzeria"
    TRATTORIA = "trattoria"
    NEGOZIO = "negozio"
    STUDIO_DENTESTICO = "studio_dentistico"
    FISIOTERAPIA = "fisioterapista"
    STUDIO_MEDICO = "studio_medico"
    POLIAMBULATORE = "poliambulatorio"


class WebsiteType(str, Enum):
    """Classification of website presence."""
    NONE = "none"
    SOCIAL_ONLY = "social_only"
    BOOKING_PLATFORM_ONLY = "booking_platform_only"
    BUILDER_SITE = "builder_site"
    OWN_SITE = "own_site"
    UNREACHABLE = "unreachable"


class WebsiteStatus(str, Enum):
    """Quality assessment of website."""
    NONE = "none"
    BROKEN = "broken"
    WEAK = "weak"
    OK = "ok"
    MODERN = "modern"


class MapsStatus(str, Enum):
    """Google Maps listing status."""
    OPERATIONAL = "operational"
    CLOSED = "closed"
    TEMPORARILY_CLOSED = "temporarily_closed"


class EmailType(str, Enum):
    """Type classification of email address."""
    GENERIC = "generic"
    ROLE = "role"
    PERSONAL = "personal"
    PEC = "pec"
    FREEMAIL = "freemail"


class EmailSource(str, Enum):
    """Source where email was found."""
    WEBSITE_PAGE = "website_page"
    MAPS = "maps"
    PAGINE_GIALLE = "pagine_gialle"
    OTHER = "other"


class ContactRole(str, Enum):
    """Role of contact person."""
    OWNER = "owner"
    MANAGER = "manager"
    GENERIC = "generic"


class MessageStatus(str, Enum):
    """Status of outbound/inbound message."""
    DRAFT = "draft"
    AWAITING_APPROVAL = "awaiting_approval"
    APPROVED = "approved"
    QUEUED = "queued"
    SENT = "sent"
    FAILED = "failed"
    BOUNCED = "bounced"
    CANCELLED = "cancelled"
    REJECTED = "rejected"


class Classification(str, Enum):
    """Classification of inbound reply."""
    INTERESTED = "interested"
    QUESTION = "question"
    NOT_INTERESTED = "not_interested"
    OUT_OF_OFFICE = "out_of_office"
    UNSUBSCRIBE = "unsubscribe"
    BOUNCE = "bounce"
    OTHER = "other"


class DealStage(str, Enum):
    """Deal pipeline stage."""
    INTERESTED = "interested"
    CALL_SCHEDULED = "call_scheduled"
    PROPOSAL_SENT = "proposal_sent"
    WON = "won"
    LOST = "lost"


class DealService(str, Enum):
    """Services included in deal."""
    WEBSITE = "website"
    SEO = "seo"
    ADS = "ads"
    AI_AUTOMATION = "ai_automation"
    MAINTENANCE = "maintenance"


class ProjectStatus(str, Enum):
    """Project status."""
    ONBOARDING = "onboarding"
    IN_DELIVERY = "in_delivery"
    REVIEW = "review"
    LIVE = "live"
    ON_HOLD = "on_hold"
    CANCELLED = "cancelled"


class PaymentStatus(str, Enum):
    """Payment status."""
    PENDING = "pending"
    PAID = "paid"
    OVERDUE = "overdue"


class RetainerStatus(str, Enum):
    """Retainer status."""
    ACTIVE = "active"
    PAUSED = "paused"
    CANCELLED = "cancelled"


class TaskStatus(str, Enum):
    """Task status."""
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    DONE = "done"


class TaskType(str, Enum):
    """Task type/category."""
    MANUAL = "manual"
    REPLY_FOLLOWUP = "reply_followup"
    PROPOSAL_SENT = "proposal_sent"
    PAYMENT_OVERDUE = "payment_overdue"
    RETAINER_RENEWAL = "retainer_renewal"


class TaskPriority(str, Enum):
    """Task priority."""
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    URGENT = "urgent"


class TaskAutoGenerated(str, Enum):
    """Whether task was auto-generated."""
    NONE = "none"
    REPLY_WITHIN_24H = "reply_within_24h"
    NO_ACTIVITY_3D = "no_activity_3d"
    PROPOSAL_NO_ANSWER = "proposal_no_answer"
    REMINDER = "reminder"

class ScrapeJobStatus(str, Enum):
    """Status of a scrape job."""
    PENDING = "pending"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    BLOCKED = "blocked"


class NicheCategory(str, Enum):
    """Business niche categories for scraping and filtering."""
    TRADES = "trades"  # Plumbers, electricians, etc.
    BEAUTY = "beauty"  # Hairdressers, salons, spas
    RESTAURANT = "restaurant"  # Restaurants, pizzerias
    SHOP = "shop"  # Retail shops
    CLINIC = "clinic"  # Dentists, medical clinics


class CompanySize(str, Enum):
    """Company size estimation."""
    SOLO = "solo"  # Solo proprietor
    MICRO = "micro"  # Micro enterprise (1-9 employees)
    SMALL = "small"  # Small enterprise (10-49 employees)


class LeadTier(str, Enum):
    """Lead qualification tier for prioritization."""
    TIER_A = "A"  # High priority
    TIER_B = "B"  # Medium priority
    TIER_C = "C"  # Low priority
