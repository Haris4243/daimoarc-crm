"""add is_deleted fields and update enum values

Revision ID: 20261130_f3a5b9c1d2e8
Revises: eedd63f6fdfe
Create Date: 2026-11-30 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy import enum as sa_enum


# revision identifiers, used by Alembic.
revision: str = '20261130_f3a5b9c1d2e8'
down_revision: Union[str, None] = 'eedd63f6fdfe'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Add is_deleted column to companies table
    with op.batch_alter_table('companies', schema=None) as batch_op:
        batch_op.add_column(sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default='0'))

    # Add is_deleted column to scrape_jobs table
    with op.batch_alter_table('scrape_jobs', schema=None) as batch_op:
        batch_op.add_column(sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default='0'))

    # Update companystatus enum to include new values
    # Note: SQLite uses the enum values stored, so we need to handle this carefully
    # The new values will be available through the Python enum, SQLite stores them as strings
    # No migration needed for SQLite enum values - they're stored as strings


def downgrade() -> None:
    # Remove is_deleted columns
    with op.batch_alter_table('scrape_jobs', schema=None) as batch_op:
        batch_op.drop_column('is_deleted')

    with op.batch_alter_table('companies', schema=None) as batch_op:
        batch_op.drop_column('is_deleted')