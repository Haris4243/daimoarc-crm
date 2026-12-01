"""Background scheduler for enrichment jobs."""
import asyncio
import logging
from datetime import datetime, timedelta
from typing import List, Optional
from dataclasses import dataclass

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from apps.api.models import Company, CompanyStatus
from apps.api import database as db_module
from .enricher import EnrichCompanyService, EnrichmentResult

logger = logging.getLogger(__name__)


@dataclass
class BatchEnrichmentResult:
    """Result of batch enrichment operation."""
    total_processed: int
    successful: int
    failed: int
    errors: List[str]
    processed_at: datetime


class EnrichmentScheduler:
    """Manages scheduled enrichment jobs."""

    def __init__(self, max_concurrent: int = 3):
        self.max_concurrent = max_concurrent
        self.scheduler = AsyncIOScheduler()
        self._running_jobs: set = set()

    def start(self):
        """Start the scheduler."""
        self.scheduler.start()
        logger.info("Enrichment scheduler started")

    def shutdown(self):
        """Shutdown the scheduler."""
        self.scheduler.shutdown()
        logger.info("Enrichment scheduler stopped")

    def add_daily_job(self, hour: int = 2, minute: int = 0):
        """Add daily enrichment job."""
        self.scheduler.add_job(
            self._run_enrichment_all,
            trigger=CronTrigger(hour=hour, minute=minute),
            id='daily_enrichment',
            replace_existing=True
        )
        logger.info(f"Added daily enrichment job at {hour:02d}:{minute:02d}")

    def add_interval_job(self, hours: int = 24):
        """Add interval-based enrichment job."""
        self.scheduler.add_job(
            self._run_enrichment_all,
            trigger=IntervalTrigger(hours=hours),
            id='interval_enrichment',
            replace_existing=True
        )
        logger.info(f"Added interval enrichment job every {hours} hours")

    async def enrich_candidates(self, max_leads: int = 50, max_per_niche: int = 10) -> BatchEnrichmentResult:
        """Enrich companies that have websites but no owner info yet."""
        start_time = datetime.utcnow()
        result = BatchEnrichmentResult(
            total_processed=0,
            successful=0,
            failed=0,
            errors=[],
            processed_at=start_time
        )

        async with db_module.async_session_maker() as db:
            # Find companies with websites but no owner name
            query = Company.__table__.select().where(
                Company.website_url != None,  # has website
                Company.owner_name == None,   # no owner name
                Company.status == CompanyStatus.NEW,
                Company.is_deleted == False
            ).limit(max_leads)

            companies_result = await db.execute(query)
            companies = companies_result.fetchall()

            service = EnrichCompanyService()
            semaphore = asyncio.Semaphore(self.max_concurrent)

            async def enrich_one(company_row):
                async with semaphore:
                    try:
                        company = await db.get(Company, company_row.company_id)
                        if company and company.website_url and not company.owner_name:
                            result_single = await service.enrich_company(str(company_row.company_id))
                            return result_single
                    except Exception as e:
                        logger.error(f"Error enriching {company_row.company_id}: {e}")
                        result.errors.append(f"{company_row.company_id}: {str(e)}")
                    return None

            tasks = [enrich_one(c) for c in companies]
            results = await asyncio.gather(*tasks)

            await service.close()

            for r in results:
                if r:
                    result.total_processed += 1
                    if r.success:
                        result.successful += 1
                    else:
                        result.failed += 1
                        if r.error:
                            result.errors.append(r.error)

        return result

    async def _run_enrichment_all(self):
        """Internal: Run enrichment on all candidates."""
        try:
            result = await self.enrich_candidates()
            logger.info(f"Enrichment complete: {result.successful}/{result.total_processed} successful")
        except Exception as e:
            logger.error(f"Enrichment job failed: {e}")


# Global scheduler instance
_scheduler: Optional[EnrichmentScheduler] = None


def get_scheduler() -> EnrichmentScheduler:
    """Get or create global scheduler instance."""
    global _scheduler
    if _scheduler is None:
        _scheduler = EnrichmentScheduler()
    return _scheduler


async def run_batch_enrichment(max_leads: int = 50) -> BatchEnrichmentResult:
    """Run a batch enrichment job immediately."""
    scheduler = get_scheduler()
    return await scheduler.enrich_candidates(max_leads=max_leads)