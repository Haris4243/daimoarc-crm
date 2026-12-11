"""Settings synchronization - load .env values into database on startup."""
import os
from typing import Dict, Any
from sqlalchemy import select

from apps.api.database import async_session_maker
from apps.api.models.system import Settings


# Settings that should be synced from .env to database
ENV_TO_SETTINGS_MAP = {
    "BASE_URL": "base_url",
    "MOCKUP_BASE_URL": "mockup_base_url",
    "SMTP_HOST": "smtp_host",
    "SMTP_PORT": "smtp_port",
    "SMTP_USER": "smtp_user",
    "SMTP_PASSWORD": "smtp_password",
    "SMTP_FROM": "smtp_from",
    "SENDING_CAP_DAILY": "daily_send_cap",
    "SENDING_CAP_HOURLY": "hourly_send_cap",
    "RAMP_WEEK_1": "ramp_week_1",
    "RAMP_WEEK_2": "ramp_week_2",
    "RAMP_WEEK_3": "ramp_week_3",
    "RAMP_WEEK_4_AND_UP": "ramp_week_4",
    "SENDING_WINDOW_MORN_START": "morning_start",
    "SENDING_WINDOW_MORN_END": "morning_end",
    "SENDING_WINDOW_EVE_START": "evening_start",
    "SENDING_WINDOW_EVE_END": "evening_end",
    "DRY_RUN": "dry_run",
    "RECIPIENT_OVERRIDE": "dry_run_recipient",
    "IMAP_HOST": "imap_host",
    "IMAP_PORT": "imap_port",
    "IMAP_USER": "imap_user",
    "IMAP_PASSWORD": "imap_password",
    "TELEGRAM_BOT_TOKEN": "telegram_bot_token",
    "TELEGRAM_CHAT_ID": "telegram_chat_id",
    "EMAIL_ALERTS_ENABLED": "email_alerts_enabled",
    "ALERT_EMAIL": "alert_email",
    "SCHEDULER_ENABLED": "scheduler_enabled",
    "ENRICHMENT_BATCH_SIZE": "enrichment_batch_size",
    "MOCKUP_BATCH_SIZE": "mockup_batch_size",
    "BACKUP_ENABLED": "backup_enabled",
    "BACKUP_SCHEDULE": "backup_schedule",
    "BACKUP_RETENTION_DAYS": "backup_retention_days",
}


def get_env_settings() -> Dict[str, Any]:
    """Extract settings from environment variables."""
    settings = {}
    for env_key, settings_key in ENV_TO_SETTINGS_MAP.items():
        value = os.getenv(env_key)
        if value is not None:
            settings[settings_key] = value
    return settings


async def sync_settings_from_env() -> Dict[str, Any]:
    """
    Sync settings from .env file to database.
    Only creates/updates if value differs from database.
    Returns dict of changed settings.
    """
    env_settings = get_env_settings()
    if not env_settings:
        return {}

    changed = {}
    async with async_session_maker() as db:
        for key, value in env_settings.items():
            # Get existing setting
            existing = await db.scalar(select(Settings).where(Settings.key == key))

            if existing:
                if existing.value != value:
                    old_value = existing.value
                    existing.value = value
                    existing.updated_at = __import__('datetime').datetime.utcnow()
                    changed[key] = {"old": old_value, "new": value}
            else:
                # Create new setting
                new_setting = Settings(key=key, value=value)
                db.add(new_setting)
                changed[key] = {"old": None, "new": value}

        if changed:
            await db.commit()

    return changed


async def get_setting(key: str, default: str = "") -> str:
    """Get a setting value from database, with fallback to default."""
    async with async_session_maker() as db:
        result = await db.scalar(select(Settings).where(Settings.key == key))
        if result:
            return result.value
        return default


async def get_base_url() -> str:
    """Get base URL from settings."""
    return await get_setting("base_url", "http://localhost:8001")


async def get_mockup_base_url() -> str:
    """Get mockup base URL from settings."""
    return await get_setting("mockup_base_url", "http://localhost:8002")