"""Telegram notifications for interested replies and alerts."""
import logging
from dataclasses import dataclass
from typing import Optional, Dict, Any
from datetime import datetime

import aiohttp

logger = logging.getLogger(__name__)


@dataclass
class TelegramConfig:
    """Telegram bot configuration."""
    bot_token: str = ""
    chat_id: str = ""
    enabled: bool = True

    @classmethod
    def from_env(cls) -> "TelegramConfig":
        """Create config from environment variables."""
        import os
        return cls(
            bot_token=os.getenv("TELEGRAM_BOT_TOKEN", ""),
            chat_id=os.getenv("TELEGRAM_CHAT_ID", ""),
            enabled=os.getenv("TELEGRAM_ENABLED", "true").lower() == "true",
        )


class TelegramNotifier:
    """Sends notifications via Telegram Bot API."""

    def __init__(self, config: Optional[TelegramConfig] = None):
        self.config = config or TelegramConfig.from_env()
        self._session: Optional[aiohttp.ClientSession] = None

    async def _get_session(self) -> aiohttp.ClientSession:
        """Get or create aiohttp session."""
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession()
        return self._session

    async def close(self):
        """Close the HTTP session."""
        if self._session and not self._session.closed:
            await self._session.close()

    async def send_message(
        self,
        text: str,
        parse_mode: str = "HTML",
        disable_web_page_preview: bool = True,
    ) -> bool:
        """Send a simple text message."""
        if not self.config.enabled or not self.config.bot_token or not self.config.chat_id:
            logger.debug("Telegram not configured, skipping")
            return False

        url = f"https://api.telegram.org/bot{self.config.bot_token}/sendMessage"
        payload = {
            "chat_id": self.config.chat_id,
            "text": text,
            "parse_mode": parse_mode,
            "disable_web_page_preview": disable_web_page_preview,
        }

        try:
            session = await self._get_session()
            async with session.post(url, json=payload) as resp:
                if resp.status == 200:
                    logger.debug("Telegram message sent successfully")
                    return True
                else:
                    error_text = await resp.text()
                    logger.error(f"Telegram send failed: {resp.status} - {error_text}")
                    return False
        except Exception as e:
            logger.error(f"Telegram send error: {e}")
            return False

    async def send_interested_reply_alert(self, data: Dict[str, Any]) -> bool:
        """Send alert for interested/question reply."""
        company = data.get("company_name", "Unknown")
        from_email = data.get("from_email", "Unknown")
        subject = data.get("subject", "No subject")
        classification = data.get("classification", "unknown")
        suggested_it = data.get("suggested_reply_it", "")
        suggested_en = data.get("suggested_reply_en", "")

        emoji = "🔥" if classification == "interested" else "❓"

        text = (
            f"{emoji} <b>Nuova risposta {classification.upper()}</b>\n\n"
            f"🏢 <b>Azienda:</b> {company}\n"
            f"📧 <b>Da:</b> {from_email}\n"
            f"📝 <b>Oggetto:</b> {subject}\n"
            f"🏷️ <b>Classificazione:</b> {classification}\n\n"
        )

        if suggested_it:
            text += f"💡 <b>Risposta suggerita (IT):</b>\n<code>{suggested_it[:300]}</code>\n\n"

        if suggested_en:
            text += f"💡 <b>Suggested reply (EN):</b>\n<code>{suggested_en[:300]}</code>\n\n"

        text += f"⏰ {datetime.utcnow().strftime('%Y-%m-%d %H:%M')} UTC"

        return await self.send_message(text)

    async def send_bounce_alert(self, data: Dict[str, Any]) -> bool:
        """Send alert for hard bounce."""
        email = data.get("email", "Unknown")
        company = data.get("company_name", "Unknown")
        reason = data.get("reason", "Unknown")

        text = (
            f"📉 <b>Hard Bounce</b>\n\n"
            f"📧 <b>Email:</b> {email}\n"
            f"🏢 <b>Azienda:</b> {company}\n"
            f"❌ <b>Motivo:</b> {reason}\n\n"
            f"L'email è stata aggiunta alla suppression list.\n"
            f"⏰ {datetime.utcnow().strftime('%Y-%m-%d %H:%M')} UTC"
        )

        return await self.send_message(text)

    async def send_unsubscribe_alert(self, data: Dict[str, Any]) -> bool:
        """Send alert for unsubscribe."""
        email = data.get("email", "Unknown")
        company = data.get("company_name", "Unknown")

        text = (
            f"🚫 <b>Disiscrizione</b>\n\n"
            f"📧 <b>Email:</b> {email}\n"
            f"🏢 <b>Azienda:</b> {company}\n\n"
            f"L'email è stata aggiunta alla suppression list.\n"
            f"⏰ {datetime.utcnow().strftime('%Y-%m-%d %H:%M')} UTC"
        )

        return await self.send_message(text)

    async def send_daily_digest(self, digest_text: str) -> bool:
        """Send daily digest message."""
        text = f"📊 <b>Digest Giornaliero</b>\n\n{digest_text}"
        return await self.send_message(text)

    async def send_system_alert(self, title: str, message: str, level: str = "warning") -> bool:
        """Send system alert (errors, pauses, etc.)."""
        emoji_map = {
            "info": "ℹ️",
            "warning": "⚠️",
            "error": "🚨",
            "critical": "🔴",
        }
        emoji = emoji_map.get(level, "⚠️")

        text = (
            f"{emoji} <b>{title}</b>\n\n"
            f"{message}\n\n"
            f"⏰ {datetime.utcnow().strftime('%Y-%m-%d %H:%M')} UTC"
        )

        return await self.send_message(text)