"""Add mockup variants and approvals tables.

Revision ID: add_mockup_workflow_tables
Revises: 20261130_f3a5b9c1d2e8
Create Date: 2026-11-30 11:00:00.000000

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import sqlite


# revision identifiers, used by Alembic.
revision = 'add_mockup_workflow_tables'
down_revision = '20261130_f3a5b9c1d2e8'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # mockup_variants table
    op.create_table(
        'mockup_variants',
        sa.Column('variant_id', sa.String(36), nullable=False),
        sa.Column('mockup_id', sa.String(36), nullable=False),
        sa.Column('name', sa.String(10), nullable=False),
        sa.Column('html_path', sa.String(500), nullable=False),
        sa.Column('changes_json', sqlite.JSON(), nullable=True),
        sa.Column('is_winner', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('visit_count', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('conversion_count', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.text('CURRENT_TIMESTAMP')),
        sa.Column('updated_at', sa.DateTime(), nullable=False, server_default=sa.text('CURRENT_TIMESTAMP')),
        sa.ForeignKeyConstraint(['mockup_id'], ['mockups.mockup_id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('variant_id')
    )
    op.create_index('ix_mockup_variants_mockup_id', 'mockup_variants', ['mockup_id'], unique=False)

    # mockup_approvals table
    op.create_table(
        'mockup_approvals',
        sa.Column('approval_id', sa.String(36), nullable=False),
        sa.Column('mockup_id', sa.String(36), nullable=False),
        sa.Column('status', sa.String(20), nullable=False, server_default='pending'),
        sa.Column('requested_by', sa.String(36), nullable=True),
        sa.Column('reviewed_by', sa.String(36), nullable=True),
        sa.Column('reviewed_at', sa.DateTime(), nullable=True),
        sa.Column('feedback', sa.Text(), nullable=True),
        sa.Column('requested_changes', sqlite.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.text('CURRENT_TIMESTAMP')),
        sa.Column('updated_at', sa.DateTime(), nullable=False, server_default=sa.text('CURRENT_TIMESTAMP')),
        sa.ForeignKeyConstraint(['mockup_id'], ['mockups.mockup_id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['requested_by'], ['users.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['reviewed_by'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('approval_id')
    )
    op.create_index('ix_mockup_approvals_mockup_id', 'mockup_approvals', ['mockup_id'], unique=False)

    # Add variant_id to mockup_visits
    op.add_column('mockup_visits', sa.Column('variant_id', sa.String(36), nullable=True))
    op.create_foreign_key('fk_mockup_visits_variant_id', 'mockup_visits', 'mockup_variants', ['variant_id'], ['variant_id'], ondelete='SET NULL')
    op.create_index('ix_mockup_visits_variant_id', 'mockup_visits', ['variant_id'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_mockup_visits_variant_id', table_name='mockup_visits')
    op.drop_constraint('fk_mockup_visits_variant_id', 'mockup_visits', type_='foreignkey')
    op.drop_column('mockup_visits', 'variant_id')

    op.drop_index('ix_mockup_approvals_mockup_id', table_name='mockup_approvals')
    op.drop_table('mockup_approvals')

    op.drop_index('ix_mockup_variants_mockup_id', table_name='mockup_variants')
    op.drop_table('mockup_variants')