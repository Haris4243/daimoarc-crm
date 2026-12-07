"""Notification dispatcher - routes events to all configured channels."""
import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Dict, Any, List, Optional

from apps.notifications.telegram_notifier import TelegramNotifier, TelegramConfig
from apps.notifications.email_alerter import EmailAlerter
from apps.notifications.daily_digest import DailyDigestGenerator, DailyStats
from apps.email.sender import SendingConfig as EmailConfig

logger = logging.getLogger(__name__)


@dataclass
class NotificationEvent:
    """A notification event to dispatch."""
    event_type: str  # interested_reply, bounce, unsubscribe, system_alert, daily_digest, warmup, pause
    data: Dict[str, Any]
    timestamp: datetime = None
    priority: str = "normal"  # low, normal, high, critical

    def __post_init__(self):
        if self.timestamp is None:
            self.timestamp = datetime.utcnow()


class NotificationDispatcher:
    """Dispatches notifications to all configured channels."""

    def __init__(
        self,
        db_session_factory,
        email_config: Optional[EmailConfig] = None,
        telegram_config: Optional[TelegramConfig] = None,
        alert_email_recipients: List[str] = None,
    ):
        self.db_session_factory = db_session_factory

        # Initialize notifiers
        self.telegram = TelegramNotifier(telegram_config or TelegramConfig.from_env())

        if email_config:
            self.email_alerter = EmailAlerter(email_config, alert_email_recipients or [])
        else:
            self.email_alerter = None

        self.digest_generator = DailyDigestGenerator(db_session_factory)

        # Event type -> channel mapping
        self._channel_map = {
            "interested_reply": ["telegram", "email"],
            "question_reply": ["telegram", "email"],
            "bounce": ["telegram", "email"],
            "unsubscribe": ["telegram", "email"],
            "system_alert": ["telegram", "email"],
            "daily_digest": ["telegram", "email"],
            "warmup": ["telegram", "email"],
            "pause": ["telegram", "email"],
        }

    async def dispatch(self, event_type: str, data: Dict[str, Any], priority: str = "normal"):
        """Dispatch a notification event to all appropriate channels."""
        event = NotificationEvent(event_type=event_type, data=data, priority=priority)

        channels = self._channel_map.get(event_type, ["telegram"])

        results = {}

        if "telegram" in channels and self.telegram.config.enabled:
            results["telegram"] = await self._dispatch_telegram(event)

        if "email" in channels and self.email_alerter:
            results["email"] = await self._dispatch_email(event)

        logger.info(f"Dispatched {event_type}: {results}")
        return results

    async def _dispatch_telegram(self, event: NotificationEvent) -> bool:
        """Dispatch to Telegram."""
        try:
            if event.event_type in ("interested_reply", "question_reply"):
                return await self.telegram.send_interested_reply_alert(event.data)
            elif event.event_type == "bounce":
                return await self.telegram.send_bounce_alert(event.data)
            elif event.event_type == "unsubscribe":
                return await self.telegram.send_unsubscribe_alert(event.data)
            elif event.event_type == "daily_digest":
                return await self.telegram.send_daily_digest(event.data.get("text", ""))
            elif event.event_type == "warmup":
                return await self.telegram.send_message(
                    f"📈 Warm-up Update\n\n"
                    f"Giorno: {event.data.get('day', '?')}\n"
                    f"Limite: {event.data.get('daily_limit', '?')}/giorno\n"
                    f"Inviate oggi: {event.data.get('sent_today', '?')}"
                )
            elif event.event_type == "pause":
                return await self.telegram.send_system_alert(
                    "Invio in Pausa",
                    f"Motivo: {event.data.get('reason', 'Sconosciuto')}\n"
                    f"Dettagli: {event.data.get('details', 'Nessuno')}",
                    level="critical"
                )
            elif event.event_type == "system_alert":
                return await self.telegram.send_system_alert(
                    event.data.get("title", "System Alert"),
                    event.data.get("message", ""),
                    event.data.get("level", "warning")
                )
            else:
                # Generic message
                return await self.telegram.send_message(
                    f"📬 {event.event_type}\n\n{event.data}"
                )
        except Exception as e:
            logger.error(f"Telegram dispatch failed for {event.event_type}: {e}")
            return False

    async def _dispatch_email(self, event: NotificationEvent) -> bool:
        """Dispatch to email."""
        try:
            if event.event_type in ("interested_reply", "question_reply"):
                return await self.email_alerter.send_interested_reply_alert(event.data)
            elif event.event_type == "bounce":
                return await self.email_alerter.send_bounce_alert(event.data)
            elif event.event_type == "unsubscribe":
                return await self.email_alerter.send_unsubscribe_alert(event.data)
            elif event.event_type == "daily_digest":
                html = event.data.get("html")
                if not html:
                    stats = event.data.get("stats")
                    if stats:
                        html = self.digest_generator.format_as_html(stats)
                if html:
                    subject = f"📊 Daily Digest — {event.data.get('date', datetime.utcnow().date())}"
                    return await self.email_alerter.send_alert(subject, html)
                return False
            elif event.event_type == "warmup":
                return await self.email_alerter.send_warmup_alert(event.data)
            elif event.event_type == "pause":
                return await self.email_alerter.send_pause_alert(event.data)
            elif event.event_type == "system_alert":
                return await self.email_alerter.send_system_alert(
                    event.data.get("title", "System Alert"),
                    event.data.get("message", ""),
                    event.data.get("level", "warning")
                )
            else:
                subject = f"DaimoArc: {event.event_type}"
                body = str(event.data)
                return await self.email_alerter.send_alert(subject, f"<pre>{body}</pre>", body)
        except Exception as e:
            logger.error(f"Email dispatch failed for {event.event_type}: {e}")
            return False

    async def send_daily_digest(self, target_date=None) -> Dict[str, bool]:
        """Generate and send daily digest."""
        stats = await self.digest_generator.generate(target_date)

        html = self.digest_generator.format_as_html(stats)
        text = self.digest_generator.format_as_text(stats)

        results = {}

        if self.telegram.config.enabled:
            results["telegram"] = await self.telegram.send_daily_digest(text)

        if self.email_alerter:
            subject = f"📊 Daily Digest — {stats.date.strftime('%d %B %Y')}"
            results["email"] = await self.email_alerter.send_alert(subject, html)

        return results

    async def close(self):
        """Close all connections."""
        await self.telegram.close()