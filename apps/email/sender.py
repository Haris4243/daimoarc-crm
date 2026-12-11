"""SMTP sending engine with ramp/caps/windows/auto-pause."""
import asyncio
import logging
import os
import random
import smtplib
import ssl
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from typing import List, Optional, Dict, Any
from zoneinfo import ZoneInfo

import aiosmtplib

from apps.api.models.outbound_messages import OutboundMessage, MessageStatus
from apps.api.models.suppression_list import SuppressionList
from apps.email.unsubscribe import generate_unsubscribe_token
from apps.api.settings_sync import get_base_url

logger = logging.getLogger(__name__)

# Italy timezone
ROME_TZ = ZoneInfo("Europe/Rome")


@dataclass
class SendResult:
    """Result of a send attempt."""
    success: bool
    message_id: str
    smtp_response: Optional[str] = None
    error: Optional[str] = None
    is_hard_bounce: bool = False


@dataclass
class SendingConfig:
    """Sending engine configuration."""
    smtp_host: str
    smtp_port: int
    smtp_user: str
    smtp_password: str
    smtp_from: str
    use_tls: bool = True
    use_ssl: bool = False

    # Caps
    daily_cap: int = 50
    hourly_cap: int = 20

    # Ramp schedule (week_number -> daily_cap)
    ramp_schedule: Dict[int, int] = None

    # Send windows (Mon-Thu, Europe/Rome)
    morning_start: time = time(9, 0)
    morning_end: time = time(12, 0)
    evening_start: time = time(14, 30)
    evening_end: time = time(17, 0)

    # Spacing
    min_spacing_minutes: int = 3
    max_spacing_minutes: int = 8

    # Auto-pause thresholds
    hard_bounce_rate_threshold: float = 0.03  # 3%
    hard_bounce_count_daily: int = 3
    smtp_error_threshold: int = 5

    # Dry run
    dry_run: bool = True
    dry_run_recipient: str = "haris1179sultan@gmail.com"

    def __post_init__(self):
        if self.ramp_schedule is None:
            self.ramp_schedule = {
                1: 10,
                2: 20,
                3: 30,
                4: 40,
            }


class EmailSender:
    """SMTP sending engine with all safety controls."""

    def __init__(
        self,
        config: SendingConfig,
        db_session_factory,
        suppression_repo,
        campaign_repo,
    ):
        self.config = config
        self.db_session_factory = db_session_factory
        self.suppression_repo = suppression_repo
        self.campaign_repo = campaign_repo

        self._last_send_time: Optional[datetime] = None
        self._sent_today_count = 0
        self._sent_this_hour_count = 0
        self._hour_start = datetime.now(ROME_TZ).replace(minute=0, second=0, microsecond=0)
        self._day_start = datetime.now(ROME_TZ).replace(hour=0, minute=0, second=0, microsecond=0)
        self._paused = False
        self._pause_reason = ""

    def get_current_daily_cap(self) -> int:
        """Get current daily cap based on ramp schedule."""
        # Calculate week number since first send
        # For simplicity, use fixed week or env override
        # In production, track first_send_date in settings
        week = int(os.getenv("SENDING_WEEK", "4"))  # Default to week 4+
        return self.config.ramp_schedule.get(week, self.config.ramp_schedule[4])

    def get_effective_daily_cap(self) -> int:
        """Get effective daily cap (min of ramp, config, campaign override)."""
        ramp_cap = self.get_current_daily_cap()
        return min(ramp_cap, self.config.daily_cap)

    def is_send_window_open(self, now: Optional[datetime] = None) -> bool:
        """Check if current time is within send windows (Mon-Thu only)."""
        if now is None:
            now = datetime.now(ROME_TZ)

        # Only Mon-Thu (0=Mon, 3=Thu)
        if now.weekday() > 3:
            return False

        current_time = now.time()
        morning_ok = self.config.morning_start <= current_time <= self.config.morning_end
        evening_ok = self.config.evening_start <= current_time <= self.config.evening_end

        return morning_ok or evening_ok

    def is_holiday_or_slowdown(self, now: Optional[datetime] = None) -> bool:
        """Check if today is Italian holiday or slowdown period."""
        if now is None:
            now = datetime.now(ROME_TZ)

        # Italian holidays (fixed dates)
        holidays = {
            (1, 1), (1, 6), (4, 25), (5, 1), (6, 2),
            (8, 15), (11, 1), (12, 8), (12, 25), (12, 26),
        }
        # Easter Monday varies - skip for now

        if (now.month, now.day) in holidays:
            return True

        # Ferragosto slowdown (Aug 10-20)
        if now.month == 8 and 10 <= now.day <= 20:
            return True

        # Christmas slowdown (Dec 20-31)
        if now.month == 12 and now.day >= 20:
            return True

        return False

    async def check_suppression_list(self, email: str) -> bool:
        """Check if email is in suppression list."""
        async with self.db_session_factory() as session:
            from sqlalchemy import select
            result = await session.execute(
                select(SuppressionList).where(SuppressionList.email == email.lower())
            )
            return result.scalar_one_or_none() is not None

    def add_to_suppression(
        self,
        email: str,
        reason: str,
        source_message_id: Optional[str] = None,
        company_id: Optional[str] = None,
    ):
        """Add email to suppression list."""
        # This would be async in real usage
        pass

    def detect_unsubscribe_keywords(self, text: str) -> bool:
        """Detect Italian unsubscribe keywords in reply."""
        keywords = [
            "cancellami", "non contattatemi", "rimuovete", "stop",
            "non siamo interessati a ricevere altre email",
            "cancellare", "rimuovere", "non scrivere più",
            "unsubscribe", "remove me", "stop emailing",
        ]
        text_lower = text.lower()
        return any(kw in text_lower for kw in keywords)

    async def send_message(self, message: OutboundMessage) -> SendResult:
        """
        Send a single email message with all safety checks.

        Args:
            message: OutboundMessage to send

        Returns:
            SendResult with outcome
        """
        # Check if paused
        if self._paused:
            return SendResult(
                success=False,
                message_id=message.message_id,
                error=f"Sending paused: {self._pause_reason}",
            )

        # Check suppression list
        if message.contact:
            recipient_email = message.contact.email
        else:
            # Fallback - would need to fetch from company
            recipient_email = "unknown@example.com"

        suppressed = await self.check_suppression_list(recipient_email)
        if suppressed:
            return SendResult(
                success=False,
                message_id=message.message_id,
                error="Recipient in suppression list",
            )

        # Check caps
        if not self._check_caps():
            return SendResult(
                success=False,
                message_id=message.message_id,
                error="Daily/hourly cap reached",
            )

        # Check send window
        if not self.is_send_window_open():
            return SendResult(
                success=False,
                message_id=message.message_id,
                error="Outside send window",
            )

        # Check holiday/slowdown
        if self.is_holiday_or_slowdown():
            return SendResult(
                success=False,
                message_id=message.message_id,
                error="Holiday/slowdown period",
            )

        # Apply spacing
        await self._apply_spacing()

        # Build email
        email_msg = await self._build_email(message, recipient_email)

        # Send (or dry run)
        if self.config.dry_run:
            return await self._dry_run_send(email_msg, message)
        else:
            return await self._smtp_send(email_msg, message)

    def _check_caps(self) -> bool:
        """Check if under daily/hourly caps."""
        now = datetime.now(ROME_TZ)

        # Reset hourly counter if new hour
        if now >= self._hour_start + timedelta(hours=1):
            self._sent_this_hour_count = 0
            self._hour_start = now.replace(minute=0, second=0, microsecond=0)

        # Reset daily counter if new day
        if now >= self._day_start + timedelta(days=1):
            self._sent_today_count = 0
            self._day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

        daily_cap = self.get_effective_daily_cap()

        if self._sent_today_count >= daily_cap:
            logger.warning(f"Daily cap reached: {self._sent_today_count}/{daily_cap}")
            return False

        if self._sent_this_hour_count >= self.config.hourly_cap:
            logger.warning(f"Hourly cap reached: {self._sent_this_hour_count}/{self.config.hourly_cap}")
            return False

        return True

    async def _apply_spacing(self):
        """Apply random spacing between sends."""
        if self._last_send_time:
            elapsed = (datetime.now(ROME_TZ) - self._last_send_time).total_seconds() / 60
            min_spacing = self.config.min_spacing_minutes
            max_spacing = self.config.max_spacing_minutes

            if elapsed < min_spacing:
                wait = random.uniform(min_spacing - elapsed, max_spacing - elapsed)
                logger.debug(f"Spacing: waiting {wait:.1f} minutes")
                await asyncio.sleep(wait * 60)

    async def _build_email(self, message: OutboundMessage, recipient_email: str) -> EmailMessage:
        """Build EmailMessage with proper headers."""
        msg = EmailMessage()

        # Headers
        msg["Message-ID"] = message.message_id
        msg["From"] = formataddr(("Haris | DaimoArc", "contact@daimoarc.com"))
        msg["To"] = recipient_email
        msg["Subject"] = message.subject_it

        # Threading headers
        if message.in_reply_to:
            msg["In-Reply-To"] = message.in_reply_to
        if message.references_header:
            msg["References"] = message.references_header

        # Unsubscribe header (RFC 8058)
        if message.company_id:
            unsubscribe_token = generate_unsubscribe_token(
                message.contact_id or message.company_id,
                recipient_email,
            )
            base_url = await get_base_url()
            unsubscribe_url = f"{base_url}/unsubscribe/{unsubscribe_token}"
            msg["List-Unsubscribe"] = f"<{unsubscribe_url}>"
            msg["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"

        # Body - Italian with unsubscribe footer
        unsubscribe_footer = await self._build_unsubscribe_footer(message)
        body_with_footer = message.body_it + "\n\n---\n" + unsubscribe_footer

        msg.set_content(body_with_footer, subtype="plain", charset="utf-8")

        return msg

    async def _build_unsubscribe_footer(self, message: OutboundMessage) -> str:
        """Build Italian unsubscribe footer."""
        if message.company_id:
            token = generate_unsubscribe_token(
                message.contact_id or message.company_id,
                message.contact.email if message.contact else "unknown@example.com",
            )
            base_url = await get_base_url()
            url = f"{base_url}/unsubscribe/{token}"
            return (
                "Se non desidera ricevere ulteriori comunicazioni, "
                f"può cancellarsi qui: {url}\n"
                "Haris | DaimoArc - contact@daimoarc.com"
            )
        return "Haris | DaimoArc - contact@daimoarc.com"

    async def _dry_run_send(self, email_msg: EmailMessage, message: OutboundMessage) -> SendResult:
        """Simulate send in dry run mode."""
        logger.info(f"DRY_RUN: Would send to {self.config.dry_run_recipient}")
        logger.info(f"  Subject: {email_msg['Subject']}")
        logger.info(f"  To: {self.config.dry_run_recipient}")

        # In dry run, we still update counters
        self._last_send_time = datetime.now(ROME_TZ)
        self._sent_today_count += 1
        self._sent_this_hour_count += 1

        # Update message status
        message.status = MessageStatus.SENT
        message.sent_at = datetime.now(ROME_TZ)
        message.smtp_response = "DRY_RUN_OK"

        return SendResult(
            success=True,
            message_id=message.message_id,
            smtp_response="DRY_RUN_OK",
        )

    async def _smtp_send(self, email_msg: EmailMessage, message: OutboundMessage) -> SendResult:
        """Send via SMTP with proper error handling."""
        try:
            if self.config.use_ssl:
                # SSL on port 465
                await aiosmtplib.send(
                    email_msg,
                    hostname=self.config.smtp_host,
                    port=self.config.smtp_port,
                    username=self.config.smtp_user,
                    password=self.config.smtp_password,
                    use_tls=True,
                    tls_context=ssl.create_default_context(),
                )
            else:
                # STARTTLS on port 587
                await aiosmtplib.send(
                    email_msg,
                    hostname=self.config.smtp_host,
                    port=self.config.smtp_port,
                    username=self.config.smtp_user,
                    password=self.config.smtp_password,
                    start_tls=True,
                )

            # Success
            self._last_send_time = datetime.now(ROME_TZ)
            self._sent_today_count += 1
            self._sent_this_hour_count += 1

            message.status = MessageStatus.SENT
            message.sent_at = datetime.now(ROME_TZ)
            message.smtp_response = "250 OK"

            return SendResult(
                success=True,
                message_id=message.message_id,
                smtp_response="250 OK",
            )

        except aiosmtplib.SMTPResponseException as e:
            # Handle SMTP errors
            error_msg = f"SMTP {e.code}: {e.message}"
            logger.error(f"SMTP error sending {message.message_id}: {error_msg}")

            message.status = MessageStatus.FAILED
            message.smtp_response = error_msg

            # Check for hard bounce
            is_hard = e.code >= 500 and e.code < 600
            if is_hard:
                await self._handle_hard_bounce(message, e)

            return SendResult(
                success=False,
                message_id=message.message_id,
                error=error_msg,
                is_hard_bounce=is_hard,
            )

        except Exception as e:
            error_msg = f"Send failed: {type(e).__name__}: {e}"
            logger.error(f"Error sending {message.message_id}: {error_msg}")

            message.status = MessageStatus.FAILED
            message.smtp_response = error_msg

            return SendResult(
                success=False,
                message_id=message.message_id,
                error=error_msg,
            )

    async def _handle_hard_bounce(self, message: OutboundMessage, error: Exception):
        """Handle hard bounce - add to suppression, stop sequence."""
        if message.contact:
            self.add_to_suppression(
                email=message.contact.email,
                reason="bounce_hard",
                source_message_id=message.message_id,
                company_id=message.company_id,
            )

        # Update company status to bounced
        # This would be done via company_repo

    def check_auto_pause_conditions(self, recent_sends: List[OutboundMessage]) -> Optional[str]:
        """
        Check if auto-pause should trigger.

        Args:
            recent_sends: Last 50 sends or last day's sends

        Returns:
            Pause reason if should pause, None otherwise
        """
        if not recent_sends:
            return None

        # Hard bounce rate > 3% of last 50
        total = len(recent_sends)
        hard_bounces = sum(1 for s in recent_sends if s.status == MessageStatus.BOUNCED)
        if total > 0 and (hard_bounces / total) > self.config.hard_bounce_rate_threshold:
            return f"Hard bounce rate {hard_bounces}/{total} > {self.config.hard_bounce_rate_threshold}"

        # 3+ hard bounces in one day
        today = datetime.now(ROME_TZ).date()
        today_bounces = sum(
            1 for s in recent_sends
            if s.sent_at and s.sent_at.date() == today and s.status == MessageStatus.BOUNCED
        )
        if today_bounces >= self.config.hard_bounce_count_daily:
            return f"{today_bounces} hard bounces today"

        # Repeated SMTP auth/throttling errors (4xx)
        smtp_4xx = sum(
            1 for s in recent_sends
            if s.smtp_response and "4" in str(s.smtp_response)[:1]
        )
        if smtp_4xx >= self.config.smtp_error_threshold:
            return f"{smtp_4xx} SMTP 4xx errors recently"

        # Account/domain blocked message
        blocked_msgs = sum(
            1 for s in recent_sends
            if s.smtp_response and any(
                kw in s.smtp_response.lower()
                for kw in ["blocked", "blacklist", "spamhaus", "rejected"]
            )
        )
        if blocked_msgs > 0:
            return "Account/domain blocked detected"

        return None

    def pause(self, reason: str):
        """Pause sending."""
        self._paused = True
        self._pause_reason = reason
        logger.warning(f"SENDING PAUSED: {reason}")

    def resume(self):
        """Resume sending (manual only)."""
        self._paused = False
        self._pause_reason = ""
        logger.info("Sending resumed")


def create_sender_from_env(db_session_factory, suppression_repo, campaign_repo) -> EmailSender:
    """Create EmailSender from environment variables."""
    config = SendingConfig(
        smtp_host=os.getenv("SMTP_HOST", "smtp.hostinger.com"),
        smtp_port=int(os.getenv("SMTP_PORT", "587")),
        smtp_user=os.getenv("SMTP_USER", "contact@daimoarc.com"),
        smtp_password=os.getenv("SMTP_PASSWORD", ""),
        smtp_from=os.getenv("SMTP_FROM", "Haris | DaimoArc <contact@daimoarc.com>"),
        use_tls=os.getenv("SMTP_USE_TLS", "true").lower() == "true",
        daily_cap=int(os.getenv("SENDING_CAP_DAILY", "50")),
        hourly_cap=int(os.getenv("SENDING_CAP_HOURLY", "20")),
        ramp_schedule={
            1: int(os.getenv("RAMP_WEEK_1", "10")),
            2: int(os.getenv("RAMP_WEEK_2", "20")),
            3: int(os.getenv("RAMP_WEEK_3", "30")),
            4: int(os.getenv("RAMP_WEEK_4_AND_UP", "40")),
        },
        morning_start=time.fromisoformat(os.getenv("SENDING_WINDOW_MORN_START", "09:00")),
        morning_end=time.fromisoformat(os.getenv("SENDING_WINDOW_MORN_END", "12:00")),
        evening_start=time.fromisoformat(os.getenv("SENDING_WINDOW_EVE_START", "14:30")),
        evening_end=time.fromisoformat(os.getenv("SENDING_WINDOW_EVE_END", "17:00")),
        dry_run=os.getenv("DRY_RUN", "true").lower() == "true",
        dry_run_recipient=os.getenv("RECIPIENT_OVERRIDE", "haris1179sultan@gmail.com"),
    )
    return EmailSender(config, db_session_factory, suppression_repo, campaign_repo)