"""Database configuration and session management."""
import os
import re
import shutil
from datetime import datetime
from pathlib import Path
from typing import AsyncGenerator

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool, Pool

from .models import Base

# Database URL from environment (use absolute path with forward slashes for cross-platform)
DB_PATH = Path(__file__).parent.parent.parent / "daimo.db"
_DEFAULT_DB_URL = f"sqlite+aiosqlite:///{DB_PATH.as_posix()}"

# Use default URL if env var is not set or is invalid (missing aiosqlite dialect)
_env_db_url = os.getenv("DATABASE_URL", "")
DATABASE_URL = _DEFAULT_DB_URL if not _env_db_url or "+aiosqlite" not in _env_db_url else _env_db_url

# Create async engine
engine: AsyncEngine = create_async_engine(
    DATABASE_URL,
    echo=False,  # Set True for debugging
    poolclass=NullPool,  # SQLite doesn't need connection pooling
    connect_args={"check_same_thread": False} if "sqlite" in DATABASE_URL else {}
)

# Session maker
async_session_maker = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    autoflush=False,
    expire_on_commit=False,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Get database session with context manager."""
    session = async_session_maker()
    try:
        yield session
    finally:
        await session.close()


async def init_db() -> None:
    """Initialize database - create all tables."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def close_db() -> None:
    """Close database connections."""
    await engine.dispose()


# Enable WAL mode for SQLite (use Pool class for sync event listener on async engine)
if "sqlite" in DATABASE_URL:
    @event.listens_for(Pool, "connect")
    def set_sqlite_pragma(dbapi_connection, connection_record):
        """Enable WAL mode and other SQLite optimizations."""
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.close()


async def backup_database() -> None:
    """Create timestamped backup copy of SQLite database."""
    # Locate project root
    PROJECT_ROOT = Path(__file__).parent.parent.parent

    # Determine DB path from DATABASE_URL or default to local project db
    db_url = DATABASE_URL
    if "sqlite" in db_url:
        # Extract path from sqlite+aiosqlite:///path or sqlite:///path
        match = re.search(r'///?(.+)', db_url)
        if match:
            extracted_path = Path(match.group(1))
            # Handle relative paths
            if not extracted_path.is_absolute():
                extracted_path = PROJECT_ROOT / extracted_path
            db_path = extracted_path
        else:
            db_path = PROJECT_ROOT / "daimo.db"
    else:
        db_path = PROJECT_ROOT / "daimo.db"

    backup_dir = PROJECT_ROOT / "backups"
    usage_tracking_dir = PROJECT_ROOT / "usage_tracking"

    # Create backup directories if they don't exist
    backup_dir.mkdir(parents=True, exist_ok=True)
    usage_tracking_dir.mkdir(parents=True, exist_ok=True)

    # Create backup filename with timestamp
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    db_backup_path = backup_dir / f"daimo_{timestamp}.db"
    usage_backup_path = usage_tracking_dir / f"usage_{timestamp}.csv"

    # Backup database (copy for consistency)
    if db_path.exists():
        try:
            shutil.copy2(db_path, db_backup_path)
            print(f"Database backed up: {db_backup_path.name}")
        except Exception as e:
            print(f"Database backup failed: {e}")

    # Backup usage tracking if it exists
    if usage_tracking_dir.exists():
        usage_files = list(usage_tracking_dir.glob("usage_*.csv"))
        if usage_files:
            try:
                latest_usage = max(usage_files, key=lambda f: f.stat().st_mtime)
                shutil.copy2(latest_usage, usage_backup_path)
                print(f"Usage tracking backed up: {usage_backup_path.name}")
            except Exception as e:
                print(f"Usage tracking backup failed: {e}")

    # Cleanup: Keep only 7 daily backups, 4 daily log backups
    try:
        # Keep 7 daily database backups
        db_backups = sorted(backup_dir.glob("daimo_*.db"), key=lambda p: p.stat().st_mtime)
        if len(db_backups) > 7:
            for old_backup in db_backups[:-7]:
                old_backup.unlink()
                print(f"Removed old backup: {old_backup.name}")

        # Keep 7 daily usage tracking backups
        usage_backups = sorted(usage_tracking_dir.glob("usage_*.csv"), key=lambda p: p.stat().st_mtime)
        if len(usage_backups) > 7:
            for old_usage in usage_backups[:-7]:
                old_usage.unlink()
                print(f"Removed old usage backup: {old_usage.name}")

    except Exception as e:
        print(f"Backup cleanup failed: {e}")

    print(f"Backup complete. Available backups:")
    for backup in sorted(backup_dir.glob("daimo_*.db"), key=lambda p: p.stat().st_mtime, reverse=True)[:3]:
        size = backup.stat().st_size / 1024  # KB
        print(f"  - {backup.name} ({size:.1f} KB)")