"""Phase 4: Email system tables.

Revision ID: phase4_email_tables
Revises: 2026_11_30_1100_add_mockup_workflow_tables
Create Date: 2026-12-05 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'phase4_email_tables'
down_revision = '2026_11_30_1100_add_mockup_workflow_tables'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Create outbound_messages table
    op.create_table(
        'outbound_messages',
        sa.Column('message_id', sa.String(255), primary_key=True),
        sa.Column('company_id', sa.String(36), sa.ForeignKey('companies.company_id'), nullable=True),
        sa.Column('contact_id', sa.String(36), sa.ForeignKey('contacts.contact_id'), nullable=True),
        sa.Column('campaign_id', sa.String(36), sa.ForeignKey('campaigns.campaign_id'), nullable=True),
        sa.Column('sequence_step', sa.Integer(), nullable=True),
        sa.Column('variant_id', sa.String(36), nullable=True),
        sa.Column('status', sa.String(50), default='draft', nullable=False),
        sa.Column('subject_it', sa.String(200), nullable=True),
        sa.Column('body_it', sa.Text(), nullable=True),
        sa.Column('body_en', sa.Text(), nullable=True),
        sa.Column('qa_passed', sa.Boolean(), default=False, nullable=False),
        sa.Column('qa_report_json', sa.JSON(), nullable=True),
        sa.Column('llm_provider', sa.String(50), nullable=True),
        sa.Column('llm_model', sa.String(100), nullable=True),
        sa.Column('scheduled_for', sa.DateTime(), nullable=True),
        sa.Column('sent_at', sa.DateTime(), nullable=True),
        sa.Column('smtp_response', sa.String(500), nullable=True),
        sa.Column('in_reply_to', sa.String(255), nullable=True),
        sa.Column('references_header', sa.String(500), nullable=True),
        sa.Column('mockup_url', sa.String(500), nullable=True),
        sa.Column('created_at', sa.DateTime(), default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), default=sa.func.now(), onupdate=sa.func.now(), nullable=False),
    )

    # Create inbound_messages table
    op.create_table(
        'inbound_messages',
        sa.Column('inbound_id', sa.String(36), primary_key=True),
        sa.Column('message_id', sa.String(255), nullable=True),
        sa.Column('in_reply_to', sa.String(255), nullable=True),
        sa.Column('references_header', sa.String(500), nullable=True),
        sa.Column('from_email', sa.String(255), nullable=False),
        sa.Column('subject', sa.String(200), nullable=True),
        sa.Column('body_text', sa.Text(), nullable=True),
        sa.Column('body_en', sa.Text(), nullable=True),
        sa.Column('received_at', sa.DateTime(), default=sa.func.now(), nullable=False),
        sa.Column('matched_company_id', sa.String(36), sa.ForeignKey('companies.company_id'), nullable=True),
        sa.Column('matched_contact_id', sa.String(36), sa.ForeignKey('contacts.contact_id'), nullable=True),
        sa.Column('is_auto_reply', sa.Boolean(), default=False, nullable=False),
        sa.Column('is_bounce_dsn', sa.Boolean(), default=False, nullable=False),
        sa.Column('classification', sa.String(50), nullable=True),
        sa.Column('classification_confidence', sa.Integer(), nullable=True),
        sa.Column('handled', sa.Boolean(), default=False, nullable=False),
        sa.Column('suggested_reply_it', sa.Text(), nullable=True),
        sa.Column('suggested_reply_en', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), default=sa.func.now(), onupdate=sa.func.now(), nullable=False),
    )

    # Create suppression_list table
    op.create_table(
        'suppression_list',
        sa.Column('suppression_id', sa.String(36), primary_key=True),
        sa.Column('email', sa.String(255), nullable=False, index=True),
        sa.Column('domain', sa.String(255), nullable=True, index=True),
        sa.Column('reason', sa.String(100), nullable=False),
        sa.Column('added_at', sa.DateTime(), default=sa.func.now(), nullable=False),
        sa.Column('source_message_id', sa.String(255), nullable=True),
        sa.Column('company_id', sa.String(36), sa.ForeignKey('companies.company_id'), nullable=True),
        sa.Column('created_at', sa.DateTime(), default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), default=sa.func.now(), onupdate=sa.func.now(), nullable=False),
    )

    # Create campaigns table
    op.create_table(
        'campaigns',
        sa.Column('campaign_id', sa.String(36), primary_key=True),
        sa.Column('name', sa.String(200), nullable=False),
        sa.Column('niche_filter', sa.String(50), nullable=True),
        sa.Column('tier_filter', sa.String(1), nullable=True),
        sa.Column('language', sa.String(10), default='it', nullable=False),
        sa.Column('status', sa.String(50), default='draft', nullable=False),
        sa.Column('daily_cap_override', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(), default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), default=sa.func.now(), onupdate=sa.func.now(), nullable=False),
    )

    # Create sequence_steps table
    op.create_table(
        'sequence_steps',
        sa.Column('step_id', sa.String(36), primary_key=True),
        sa.Column('campaign_id', sa.String(36), sa.ForeignKey('campaigns.campaign_id'), nullable=False),
        sa.Column('step_number', sa.Integer(), nullable=False),
        sa.Column('delay_business_days', sa.Integer(), default=0, nullable=False),
        sa.Column('prompt_template_ref', sa.String(100), nullable=True),
        sa.Column('created_at', sa.DateTime(), default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), default=sa.func.now(), onupdate=sa.func.now(), nullable=False),
    )

    # Create email_variants table
    op.create_table(
        'email_variants',
        sa.Column('variant_id', sa.String(36), primary_key=True),
        sa.Column('campaign_id', sa.String(36), sa.ForeignKey('campaigns.campaign_id'), nullable=False),
        sa.Column('step_number', sa.Integer(), nullable=False),
        sa.Column('label', sa.String(10), nullable=True),
        sa.Column('subject_template', sa.String(200), nullable=True),
        sa.Column('opener_style', sa.String(200), nullable=True),
        sa.Column('cta_style', sa.String(200), nullable=True),
        sa.Column('active', sa.Boolean(), default=True, nullable=False),
        sa.Column('sends', sa.Integer(), default=0, nullable=False),
        sa.Column('replies', sa.Integer(), default=0, nullable=False),
        sa.Column('positive_replies', sa.Integer(), default=0, nullable=False),
        sa.Column('created_at', sa.DateTime(), default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), default=sa.func.now(), onupdate=sa.func.now(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table('email_variants')
    op.drop_table('sequence_steps')
    op.drop_table('campaigns')
    op.drop_table('suppression_list')
    op.drop_table('inbound_messages')
    op.drop_table('outbound_messages')