"""Entry point to run the scheduler."""
import asyncio
from apps.scheduler import run_scheduler

if __name__ == "__main__":
    asyncio.run(run_scheduler())