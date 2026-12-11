"""APScheduler for background jobs (enrichment, email sending, scraping, etc.)."""
import asyncio
import logging
import os
from contextlib import asynccontextmanager

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from apps.api import database as db_module
from apps.api.models import Company, CompanyStatus, Settings, SystemEvent
from apps.enrichment.scheduler import EnrichmentScheduler, get_scheduler
from apps.email.sender import create_sender_from_env
from apps.email.imap_poller import IMAPPoller, create_imap_config_from_env
from apps.email.inbound_processor import InboundProcessor

logger = logging.getLogger(__name__)

# Global scheduler instance
_scheduler: AsyncIOScheduler = None
_enrichment_scheduler: EnrichmentScheduler = None
_imap_poller: IMAPPoller = None
_inbound_processor: InboundProcessor = None


def create_scheduler() -> AsyncIOScheduler:
    """Create and configure the APScheduler instance."""
    global _scheduler
    _scheduler = AsyncIOScheduler(timezone="Europe/Rome")
    return _scheduler


async def start_jobs(scheduler: AsyncIOScheduler):
    """Start all background jobs."""
    global _enrichment_scheduler, _imap_poller, _inbound_processor

    # Enrichment scheduler
    _enrichment_scheduler = get_scheduler()
    _enrichment_scheduler.scheduler = scheduler
    # Don't start _enrichment_scheduler.start() - we use the main scheduler
    # _enrichment_scheduler.start()

    # Add daily enrichment job at 2 AM
    hour = int(os.getenv("SCRAPE_START_HOUR", "2"))
    _enrichment_scheduler.add_daily_job(hour=hour, minute=0)

    # Inbound processor (needed for IMAP poller handler)
    _inbound_processor = InboundProcessor(db_module.async_session_maker)

    # IMAP poller (check for replies every 5 minutes) - only if IMAP configured
    imap_config = create_imap_config_from_env()
    if imap_config.host and imap_config.username and imap_config.password:
        _imap_poller = IMAPPoller(
            config=imap_config,
            message_handler=_inbound_processor.process_raw_email
        )
        await _imap_poller.start()
        logger.info("IMAP poller started")
    else:
        logger.info("IMAP not configured, skipping IMAP poller")

    # Inbound processor cleanup (process pending every 2 minutes) - for non-IMAP messages
    scheduler.add_job(
        _inbound_processor.process_pending,
        trigger=IntervalTrigger(minutes=2),
        id='inbound_processor',
        replace_existing=True
    )

    # Email sender queue processor (every 1 minute during sending windows)
    scheduler.add_job(
        process_email_queue,
        trigger=IntervalTrigger(minutes=1),
        id='email_sender',
        replace_existing=True
    )

    # Daily stats / digest (at 6 AM)
    scheduler.add_job(
        generate_daily_digest_job,
        trigger=CronTrigger(hour=6, minute=0),
        id='daily_digest',
        replace_existing=True
    )

    # Database backup (at 3 AM)
    scheduler.add_job(
        backup_database_job,
        trigger=CronTrigger(hour=3, minute=0),
        id='backup_database',
        replace_existing=True
    )

    logger.info("All background jobs scheduled")


async def process_email_queue():
    """Process pending emails in the queue."""
    try:
        from apps.email.sender import EmailSender
        from apps.api.models import OutboundMessage, MessageStatus
        from sqlalchemy import select, and_
        from datetime import datetime, time
        import pytz

        # Check if we're in sending window
        rome_tz = pytz.timezone("Europe/Rome")
        now_rome = datetime.now(rome_tz)
        current_time = now_rome.time()

        # Get sending windows from settings
        async with db_module.async_session_maker() as db:
            morn_start_setting = await db.scalar(select(Settings).where(Settings.key == "sending_window_morn_start"))
            morn_end_setting = await db.scalar(select(Settings).where(Settings.key == "sending_window_morn_end"))
            eve_start_setting = await db.scalar(select(Settings).where(Settings.key == "sending_window_eve_start"))
            eve_end_setting = await db.scalar(select(Settings).where(Settings.key == "sending_window_eve_end"))

            morn_start = time.fromisoformat(morn_start_setting.value) if morn_start_setting else time(9, 0)
            morn_end = time.fromisoformat(morn_end_setting.value) if morn_end_setting else time(12, 0)
            eve_start = time.fromisoformat(eve_start_setting.value) if eve_start_setting else time(14, 30)
            eve_end = time.fromisoformat(eve_end_setting.value) if eve_end_setting else time(17, 0)

            in_morning = morn_start <= current_time <= morn_end
            in_evening = eve_start <= current_time <= eve_end

            if not (in_morning or in_evening):
                return  # Not in sending window

            # Get pending emails
            result = await db.execute(
                select(OutboundMessage).where(
                    and_(
                        OutboundMessage.status == MessageStatus.QUEUED,
                        OutboundMessage.scheduled_at <= datetime.utcnow()
                    )
                ).order_by(OutboundMessage.scheduled_at).limit(20)
            )
            messages = result.scalars().all()

            if not messages:
                return

            sender = create_sender_from_env()

            for msg in messages:
                try:
                    success = await sender.send_email(
                        to_email=msg.to_email,
                        subject=msg.subject,
                        html_body=msg.html_body,
                        text_body=msg.text_body,
                        message_id=msg.message_id,
                        headers=msg.headers_json
                    )

                    if success:
                        msg.status = MessageStatus.SENT
                        msg.sent_at = datetime.utcnow()
                    else:
                        msg.status = MessageStatus.FAILED
                        msg.error_message = "SMTP send failed"

                    await db.commit()

                except Exception as e:
                    logger.error(f"Error sending email {msg.outbound_id}: {e}")
                    msg.status = MessageStatus.FAILED
                    msg.error_message = str(e)
                    await db.commit()

            await sender.close()

    except Exception as e:
        logger.error(f"Error in email queue processor: {e}")


async def generate_daily_digest_job():
    """Generate and send daily digest."""
    try:
        from apps.notifications.daily_digest import DailyDigestGenerator
        from apps.notifications.dispatcher import NotificationDispatcher
        from apps.notifications.email_alerter import EmailAlerter
        from apps.notifications.telegram_notifier import TelegramNotifier

        generator = DailyDigestGenerator()
        stats = await generator.generate()

        dispatcher = NotificationDispatcher()

        # Add email alerter
        email_alerter = EmailAlerter()
        dispatcher.add_channel(email_alerter)

        # Add telegram if configured
        from apps.notifications.telegram_notifier import TelegramConfig
        if TelegramConfig.is_configured():
            telegram = TelegramNotifier()
            dispatcher.add_channel(telegram)

        await dispatcher.send_daily_digest(stats)

    except Exception as e:
        logger.error(f"Error generating daily digest: {e}")


async def backup_database_job():
    """Backup the database."""
    try:
        from apps.api.database import backup_database
        await backup_database()
        logger.info("Database backup completed")
    except Exception as e:
        logger.error(f"Error backing up database: {e}")


async def run_scheduler():
    """Main entry point to run the scheduler."""
    # Configure logging
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )

    scheduler = create_scheduler()
    await start_jobs(scheduler)
    scheduler.start()

    logger.info("Scheduler started. Press Ctrl+C to stop.")

    try:
        # Keep running
        while True:
            await asyncio.sleep(60)
    except KeyboardInterrupt:
        logger.info("Shutting down scheduler...")
    finally:
        scheduler.shutdown()
        # _enrichment_scheduler is not started separately (uses main scheduler)
        # if _enrichment_scheduler:
        #     _enrichment_scheduler.shutdown()


if __name__ == "__main__":
    asyncio.run(run_scheduler())