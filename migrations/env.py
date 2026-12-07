"""Alembic environment configuration for DaimoArc CRM."""
from logging.config import fileConfig
import os
import sys
from pathlib import Path

# Increase recursion limit for Python 3.14 compatibility
sys.setrecursionlimit(5000)

from sqlalchemy import engine_from_config, pool, text
from alembic import context
from alembic.config import Config

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

# this is the Alembic Config object
# In alembic 1.14.x, context.config is not available at module load time
# Create Config object directly
config = Config(Path(__file__).parent.parent / "alembic.ini")

# Set database URL for alembic (use sync SQLite dialect, ignore env var aiosqlite)
project_root = Path(__file__).parent.parent
database_url = f"sqlite:///{project_root / 'daimo.db'}"
config.set_main_option("sqlalchemy.url", database_url)

# Import Base only for target metadata (lazy import to avoid circular dependencies)
from apps.api.models import Base

# Interpret the config file for Python logging
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Target metadata for autogenerate
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode."""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        compare_server_default=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""
    # SQLite specific: use engine_from_config with sync dialect
    connectable = engine_from_config(
        {"sqlalchemy.url": database_url},
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        # Enable WAL mode for SQLite
        if "sqlite" in database_url:
            connection.execute(text("PRAGMA journal_mode=WAL"))

        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            compare_server_default=True,
        )

        with context.begin_transaction():
            context.run_migrations()


# Call the appropriate migration function based on context
# This must be at module level, not inside a function, for alembic to detect it
if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()