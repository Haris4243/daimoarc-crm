"""Database configuration and session management."""
import os
from contextlib import asynccontextmanager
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


@asynccontextmanager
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
