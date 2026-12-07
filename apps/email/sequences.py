"""Sequence engine with A/B variant assignment and business-day scheduling."""
import logging
import random
from dataclasses import dataclass
from datetime import datetime, date, timedelta
from typing import List, Optional, Dict, Any, Tuple
from enum import Enum

from apps.api.models.campaigns import EmailVariant, SequenceStep, Campaign
from apps.api.models.outbound_messages import OutboundMessage, MessageStatus
from apps.api.models.enums import CompanyStatus

logger = logging.getLogger(__name__)


class SequenceAction(str, Enum):
    """Action to take on sequence."""
    CONTINUE = "continue"
    STOP = "stop"
    PAUSE = "pause"
    SKIP = "skip"


@dataclass
class SequenceSchedule:
    """Scheduled sequence step."""
    step_number: int
    scheduled_for: datetime
    variant_id: str
    subject: str
    body_it: str
    body_en: str
    mockup_url: str


@dataclass
class VariantStats:
    """Statistics for A/B variant."""
    variant_id: str
    label: str
    step_number: int
    sends: int
    replies: int
    positive_replies: int
    reply_rate: float
    positive_rate: float


class SequenceEngine:
    """Manages multi-step email sequences with A/B testing."""

    # Italian public holidays 2025-2026 (month, day)
    ITALIAN_HOLIDAYS = {
        (1, 1), (1, 6), (4, 21), (4, 25), (5, 1), (6, 2),
        (8, 15), (11, 1), (12, 8), (12, 25), (12, 26),
    }

    # Ferragosto period (mid-August slowdown)
    FERRAGOSTO_START = (8, 10)
    FERRAGOSTO_END = (8, 20)

    # Christmas period slowdown
    CHRISTMAS_START = (12, 20)
    CHRISTMAS_END = (12, 31)

    def __init__(
        self,
        default_delays: Optional[List[int]] = None,
        business_days_only: bool = True,
        holiday_slowdown: bool = True,
    ):
        # Default delays: day 0, +4, +10 business days
        self.default_delays = default_delays or [0, 4, 10]
        self.business_days_only = business_days_only
        self.holiday_slowdown = holiday_slowdown

    def calculate_schedule(
        self,
        start_date: datetime,
        delays: Optional[List[int]] = None,
    ) -> List[datetime]:
        """
        Calculate send dates for each sequence step.

        Args:
            start_date: First send date (day 0)
            delays: Business day delays for each step (default: [0, 4, 10])

        Returns:
            List of scheduled datetimes for each step
        """
        delays = delays or self.default_delays
        schedules = []

        for delay in delays:
            if delay == 0:
                send_date = start_date
            else:
                send_date = self._add_business_days(start_date, delay)

            # Apply holiday slowdowns
            send_date = self._apply_holiday_adjustments(send_date)
            schedules.append(send_date)

        return schedules

    def _add_business_days(self, start: datetime, days: int) -> datetime:
        """Add business days to a date, skipping weekends."""
        if not self.business_days_only:
            return start + timedelta(days=days)

        current = start
        added = 0
        while added < days:
            current += timedelta(days=1)
            # Skip weekends (5=Saturday, 6=Sunday)
            if current.weekday() < 5:
                # Check holidays
                if not self._is_holiday(current):
                    added += 1
        return current

    def _is_holiday(self, dt: datetime) -> bool:
        """Check if date is Italian public holiday."""
        if not self.holiday_slowdown:
            return False
        return (dt.month, dt.day) in self.ITALIAN_HOLIDAYS

    def _is_ferragosto(self, dt: datetime) -> bool:
        """Check if date is in Ferragosto slowdown period."""
        if not self.holiday_slowdown:
            return False
        start_m, start_d = self.FERRAGOSTO_START
        end_m, end_d = self.FERRAGOSTO_END
        check = (dt.month, dt.day)
        return (start_m, start_d) <= check <= (end_m, end_d)

    def _is_christmas_slowdown(self, dt: datetime) -> bool:
        """Check if date is in Christmas slowdown period."""
        if not self.holiday_slowdown:
            return False
        start_m, start_d = self.CHRISTMAS_START
        end_m, end_d = self.CHRISTMAS_END
        check = (dt.month, dt.day)
        return (start_m, start_d) <= check <= (end_m, end_d)

    def _apply_holiday_adjustments(self, dt: datetime) -> datetime:
        """Apply holiday/slowdown adjustments to send time."""
        # If holiday, move to next business day
        if self._is_holiday(dt):
            logger.info(f"Holiday on {dt.date()}, moving to next business day")
            return self._add_business_days(dt, 1)

        # Ferragosto/Christmas: add 1-2 extra days randomly
        if self._is_ferragosto(dt) or self._is_christmas_slowdown(dt):
            extra = random.randint(1, 2)
            logger.info(f"Slowdown period, adding {extra} extra days")
            return self._add_business_days(dt, extra)

        return dt

    def assign_variant(
        self,
        variants: List[EmailVariant],
        step_number: int,
    ) -> EmailVariant:
        """
        Assign A/B variant using balanced random allocation.

        Args:
            variants: List of active variants for this step
            step_number: Current sequence step

        Returns:
            Selected variant
        """
        step_variants = [v for v in variants if v.step_number == step_number and v.active]
        if not step_variants:
            raise ValueError(f"No active variants for step {step_number}")

        # Weighted by inverse of sends (favor less-sent variants for balance)
        weights = []
        for v in step_variants:
            sends = max(v.sends, 1)  # Avoid division by zero
            weights.append(1.0 / sends)

        # Normalize weights
        total = sum(weights)
        weights = [w / total for w in weights]

        # Random weighted choice
        chosen = random.choices(step_variants, weights=weights, k=1)[0]
        return chosen

    def should_continue_sequence(
        self,
        company_status: str,
        inbound_classification: Optional[str] = None,
        is_bounce: bool = False,
        is_auto_reply: bool = False,
        oof_return_date: Optional[date] = None,
    ) -> Tuple[SequenceAction, Optional[date]]:
        """
        Determine if sequence should continue, stop, or pause.

        Returns:
            (action, resume_date_if_paused)
        """
        # Stop conditions
        if company_status in [CompanyStatus.REPLIED, CompanyStatus.INTERESTED]:
            return SequenceAction.STOP, None

        if company_status in [CompanyStatus.UNSUBSCRIBED, CompanyStatus.BOUNCED]:
            return SequenceAction.STOP, None

        if is_bounce:
            return SequenceAction.STOP, None

        # Inbound reply handling
        if inbound_classification:
            if inbound_classification in ["interested", "question"]:
                return SequenceAction.STOP, None  # Human will take over
            if inbound_classification == "unsubscribe":
                return SequenceAction.STOP, None
            if inbound_classification == "not_interested":
                return SequenceAction.STOP, None

        # Pause conditions
        if is_auto_reply and oof_return_date:
            # Pause until return date + buffer
            resume = datetime.combine(oof_return_date, datetime.min.time()) + timedelta(days=1)
            return SequenceAction.PAUSE, resume.date()

        if is_auto_reply and not oof_return_date:
            # Default pause 5 business days
            resume = self._add_business_days(datetime.now(), 5).date()
            return SequenceAction.PAUSE, resume

        return SequenceAction.CONTINUE, None

    def calculate_variant_stats(
        self,
        variants: List[EmailVariant],
    ) -> List[VariantStats]:
        """Calculate statistics for all variants."""
        stats = []
        for v in variants:
            reply_rate = v.replies / v.sends if v.sends > 0 else 0
            positive_rate = v.positive_replies / v.sends if v.sends > 0 else 0
            stats.append(VariantStats(
                variant_id=v.variant_id,
                label=v.label or "A",
                step_number=v.step_number,
                sends=v.sends,
                replies=v.replies,
                positive_replies=v.positive_replies,
                reply_rate=reply_rate,
                positive_rate=positive_rate,
            ))
        return stats

    def get_winning_variant(
        self,
        variants: List[EmailVariant],
        step_number: int,
        min_sends_per_variant: int = 100,
    ) -> Optional[EmailVariant]:
        """
        Get winning variant for a step (only after min_sends threshold).

        Args:
            variants: All variants for the campaign
            step_number: Step to check
            min_sends_per_variant: Minimum sends before promoting winner

        Returns:
            Winning variant or None if not enough data
        """
        step_variants = [v for v in variants if v.step_number == step_number and v.active]
        if len(step_variants) < 2:
            return step_variants[0] if step_variants else None

        # Check if all variants have enough sends
        if any(v.sends < min_sends_per_variant for v in step_variants):
            return None  # Not enough data

        # Winner = highest positive reply rate
        winner = max(step_variants, key=lambda v: v.positive_replies / max(v.sends, 1))
        return winner

    def create_outbound_messages(
        self,
        company_id: str,
        contact_id: str,
        campaign_id: str,
        drafts: List[Any],  # EmailDraft from composer
        variants: List[EmailVariant],
        start_date: datetime,
    ) -> List[OutboundMessage]:
        """
        Create OutboundMessage records for a full sequence.

        Args:
            company_id: Target company
            contact_id: Target contact
            campaign_id: Campaign ID
            drafts: List of EmailDraft (one per step)
            variants: Available variants for this campaign
            start_date: When to start the sequence

        Returns:
            List of OutboundMessage records (not yet saved)
        """
        schedules = self.calculate_schedule(start_date)
        messages = []

        for i, (draft, scheduled_for) in enumerate(zip(drafts, schedules)):
            step_number = draft.step_number

            # Assign variant
            variant = self.assign_variant(variants, step_number)

            # Use variant-specific content if available, else use draft defaults
            subject = draft.subject_it
            body_it = draft.body_it
            body_en = draft.body_en

            msg = OutboundMessage(
                message_id=f"<{campaign_id}-{company_id}-{step_number}-{datetime.now().timestamp()}@daimoarc.com>",
                company_id=company_id,
                contact_id=contact_id,
                campaign_id=campaign_id,
                sequence_step=step_number,
                variant_id=variant.variant_id,
                status=MessageStatus.DRAFT,
                subject_it=subject,
                body_it=body_it,
                body_en=body_en,
                qa_passed=False,  # Will be set by QA gate
                mockup_url=draft.qa_report.get("mockup_url"),
                scheduled_for=scheduled_for,
            )
            messages.append(msg)

        return messages


def calculate_next_send_time(
    last_send: datetime,
    delay_business_days: int,
    holidays: bool = True,
) -> datetime:
    """Calculate next send time given last send and delay."""
    engine = SequenceEngine(holiday_slowdown=holidays)
    return engine._add_business_days(last_send, delay_business_days)


def is_send_window_open(
    now: datetime,
    morning_start: str = "09:00",
    morning_end: str = "12:00",
    evening_start: str = "14:30",
    evening_end: str = "17:00",
    timezone: str = "Europe/Rome",
) -> bool:
    """Check if current time is within send windows (Mon-Thu only)."""
    # Only Mon-Thu (0=Mon, 3=Thu)
    if now.weekday() > 3:
        return False

    # Parse time windows
    morn_start = datetime.strptime(morning_start, "%H:%M").time()
    morn_end = datetime.strptime(morning_end, "%H:%M").time()
    eve_start = datetime.strptime(evening_start, "%H:%M").time()
    eve_end = datetime.strptime(evening_end, "%H:%M").time()

    current_time = now.time()

    return (morn_start <= current_time <= morn_end) or (eve_start <= current_time <= eve_end)