"""Add missing task columns (due_at, is_deleted, deal_id, done_at).

Revision ID: add_task_columns
Revises: phase4_email_tables
Create Date: 2026-12-16 00:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'add_task_columns'
down_revision = 'phase4_email_tables'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Add due_at column to tasks table (was named due_date in original migration)
    with op.batch_alter_table('tasks', schema=None) as batch_op:
        batch_op.add_column(sa.Column('due_at', sa.DateTime(), nullable=True))

    # Add is_deleted column to tasks table
    with op.batch_alter_table('tasks', schema=None) as batch_op:
        batch_op.add_column(sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default='0'))

    # Add deal_id column to tasks table
    with op.batch_alter_table('tasks', schema=None) as batch_op:
        batch_op.add_column(sa.Column('deal_id', sa.String(36), nullable=True))

    # Add done_at column to tasks table
    with op.batch_alter_table('tasks', schema=None) as batch_op:
        batch_op.add_column(sa.Column('done_at', sa.DateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('tasks', schema=None) as batch_op:
        batch_op.drop_column('done_at')

    with op.batch_alter_table('tasks', schema=None) as batch_op:
        batch_op.drop_column('deal_id')

    with op.batch_alter_table('tasks', schema=None) as batch_op:
        batch_op.drop_column('is_deleted')

    with op.batch_alter_table('tasks', schema=None) as batch_op:
        batch_op.drop_column('due_at')