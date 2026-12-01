#!/usr/bin/env python
"""Create database directly without Alembic/ORM to avoid Python 3.14 recursion issue."""
import sqlite3
import os
import sys
from datetime import datetime

DB_PATH = "daimo.db"

def create_database():
    # Remove old database
    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)
    if os.path.exists(DB_PATH + '-wal'):
        os.remove(DB_PATH + '-wal')
    if os.path.exists(DB_PATH + '-shm'):
        os.remove(DB_PATH + '-shm')

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    # Enable WAL mode
    cursor.execute('PRAGMA journal_mode=WAL')

    # === INITIAL SCHEMA ===
    print("Creating initial schema...")

    # campaigns
    cursor.execute('''
        CREATE TABLE campaigns (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL UNIQUE,
            niche_filter TEXT,
            tier_filter TEXT,
            language TEXT NOT NULL,
            status TEXT NOT NULL,
            daily_cap_override INTEGER,
            created_at TIMESTAMP NOT NULL,
            updated_at TIMESTAMP NOT NULL,
            is_deleted BOOLEAN NOT NULL
        )
    ''')
    cursor.execute('CREATE INDEX ix_campaigns_is_deleted ON campaigns(is_deleted)')

    # cities
    cursor.execute('''
        CREATE TABLE cities (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            province TEXT NOT NULL,
            region TEXT NOT NULL,
            population INTEGER NOT NULL,
            lat REAL NOT NULL,
            lng REAL NOT NULL,
            priority_rank INTEGER NOT NULL,
            created_at TIMESTAMP NOT NULL,
            updated_at TIMESTAMP NOT NULL
        )
    ''')
    cursor.execute('CREATE UNIQUE INDEX ix_cities_name ON cities(name)')
    cursor.execute('CREATE INDEX ix_cities_priority_rank ON cities(priority_rank)')
    cursor.execute('CREATE INDEX ix_cities_province ON cities(province)')

    # job_runs
    cursor.execute('''
        CREATE TABLE job_runs (
            id TEXT PRIMARY KEY,
            job_name TEXT NOT NULL,
            started_at TIMESTAMP NOT NULL,
            finished_at TIMESTAMP,
            status TEXT NOT NULL,
            items_processed INTEGER NOT NULL,
            error TEXT,
            context_json TEXT,
            created_at TIMESTAMP NOT NULL
        )
    ''')
    cursor.execute('CREATE INDEX ix_job_runs_job_name ON job_runs(job_name)')
    cursor.execute('CREATE INDEX ix_job_runs_name_started ON job_runs(job_name, started_at)')

    # llm_usage
    cursor.execute('''
        CREATE TABLE llm_usage (
            id TEXT PRIMARY KEY,
            provider TEXT NOT NULL,
            model TEXT NOT NULL,
            tokens INTEGER NOT NULL,
            calls INTEGER NOT NULL,
            date TIMESTAMP NOT NULL
        )
    ''')
    cursor.execute('CREATE INDEX ix_llm_usage_date ON llm_usage(date)')
    cursor.execute('CREATE INDEX ix_llm_usage_provider ON llm_usage(provider)')
    cursor.execute('CREATE INDEX ix_llm_usage_provider_date ON llm_usage(provider, date)')

    # settings
    cursor.execute('''
        CREATE TABLE settings (
            id TEXT PRIMARY KEY,
            key TEXT NOT NULL UNIQUE,
            value TEXT NOT NULL,
            value_type TEXT NOT NULL,
            description TEXT,
            editable BOOLEAN NOT NULL,
            created_at TIMESTAMP NOT NULL,
            updated_at TIMESTAMP NOT NULL
        )
    ''')
    cursor.execute('CREATE UNIQUE INDEX ix_settings_key ON settings(key)')

    # suppression_list
    cursor.execute('''
        CREATE TABLE suppression_list (
            id TEXT PRIMARY KEY,
            email TEXT NOT NULL UNIQUE,
            domain TEXT,
            reason TEXT NOT NULL,
            added_at TIMESTAMP NOT NULL,
            source_message_id TEXT,
            created_at TIMESTAMP NOT NULL,
            updated_at TIMESTAMP NOT NULL
        )
    ''')
    cursor.execute('CREATE INDEX ix_suppression_list_domain ON suppression_list(domain)')
    cursor.execute('CREATE UNIQUE INDEX ix_suppression_list_email ON suppression_list(email)')

    # system_events
    cursor.execute('''
        CREATE TABLE system_events (
            id TEXT PRIMARY KEY,
            level TEXT NOT NULL,
            component TEXT NOT NULL,
            message TEXT NOT NULL,
            context_json TEXT,
            created_at TIMESTAMP NOT NULL
        )
    ''')
    cursor.execute('CREATE INDEX ix_system_events_component ON system_events(component)')
    cursor.execute('CREATE INDEX ix_system_events_created_at ON system_events(created_at)')

    # tasks
    cursor.execute('''
        CREATE TABLE tasks (
            id TEXT PRIMARY KEY,
            related_type TEXT NOT NULL,
            related_id TEXT NOT NULL,
            title TEXT NOT NULL,
            due_at TIMESTAMP,
            done_at TIMESTAMP,
            auto_generated BOOLEAN NOT NULL,
            created_at TIMESTAMP NOT NULL,
            updated_at TIMESTAMP NOT NULL,
            is_deleted BOOLEAN NOT NULL,
            deal_id TEXT
        )
    ''')
    cursor.execute('CREATE INDEX ix_tasks_due_at ON tasks(due_at)')
    cursor.execute('CREATE INDEX ix_tasks_is_deleted ON tasks(is_deleted)')
    cursor.execute('CREATE INDEX ix_tasks_related_id ON tasks(related_id)')
    cursor.execute('CREATE INDEX ix_tasks_deal_id ON tasks(deal_id)')

    # scrape_jobs - job_id is the PK column name
    cursor.execute('''
        CREATE TABLE scrape_jobs (
            job_id TEXT PRIMARY KEY,
            city_id TEXT NOT NULL,
            niche TEXT NOT NULL,
            query_text TEXT NOT NULL,
            status TEXT NOT NULL,
            attempts INTEGER NOT NULL,
            started_at TIMESTAMP,
            finished_at TIMESTAMP,
            results_count INTEGER NOT NULL,
            new_leads_count INTEGER NOT NULL,
            error TEXT,
            created_at TIMESTAMP NOT NULL,
            updated_at TIMESTAMP NOT NULL,
            is_deleted BOOLEAN NOT NULL,
            FOREIGN KEY(city_id) REFERENCES cities(id)
        )
    ''')
    cursor.execute('CREATE INDEX ix_scrape_jobs_city_id ON scrape_jobs(city_id)')
    cursor.execute('CREATE INDEX ix_scrape_jobs_is_deleted ON scrape_jobs(is_deleted)')
    cursor.execute('CREATE INDEX ix_scrape_jobs_niche ON scrape_jobs(niche)')
    cursor.execute('CREATE INDEX ix_scrape_jobs_status ON scrape_jobs(status)')

    # sequences
    cursor.execute('''
        CREATE TABLE sequences (
            id TEXT PRIMARY KEY,
            campaign_id TEXT NOT NULL,
            name TEXT NOT NULL,
            step_count INTEGER NOT NULL,
            created_at TIMESTAMP NOT NULL,
            updated_at TIMESTAMP NOT NULL,
            is_deleted BOOLEAN NOT NULL,
            FOREIGN KEY(campaign_id) REFERENCES campaigns(id)
        )
    ''')
    cursor.execute('CREATE INDEX ix_sequences_campaign_id ON sequences(campaign_id)')
    cursor.execute('CREATE INDEX ix_sequences_is_deleted ON sequences(is_deleted)')

    # companies - company_id is the PK column name
    cursor.execute('''
        CREATE TABLE companies (
            company_id TEXT PRIMARY KEY,
            business_name TEXT NOT NULL,
            legal_name TEXT,
            vat_number TEXT,
            ateco_code TEXT,
            google_place_id TEXT UNIQUE,
            maps_url TEXT UNIQUE,
            domain TEXT UNIQUE,
            phone_e164 TEXT UNIQUE,
            niche TEXT NOT NULL,
            sub_niche TEXT,
            maps_category TEXT,
            size_estimate TEXT NOT NULL,
            address TEXT,
            city TEXT,
            province TEXT,
            region TEXT,
            postal_code TEXT,
            lat REAL,
            lng REAL,
            maps_status TEXT,
            google_rating REAL,
            google_review_count INTEGER,
            price_level INTEGER,
            opening_hours_json TEXT,
            website_url TEXT,
            website_type TEXT NOT NULL,
            website_status TEXT NOT NULL,
            facebook_url TEXT,
            instagram_url TEXT,
            linkedin_url TEXT,
            other_social_json TEXT,
            owner_name TEXT,
            owner_name_source TEXT,
            owner_name_confidence INTEGER,
            is_chain BOOLEAN NOT NULL,
            is_public_body BOOLEAN NOT NULL,
            reject_reason TEXT,
            tier TEXT,
            fit_score INTEGER,
            pain_summary TEXT,
            weakness_tags TEXT,
            source TEXT NOT NULL,
            source_query TEXT,
            scrape_job_id TEXT,
            scraped_at TIMESTAMP,
            status TEXT NOT NULL,
            status_changed_at TIMESTAMP NOT NULL,
            last_verified_at TIMESTAMP,
            next_refresh_at TIMESTAMP,
            crm_notes TEXT,
            created_at TIMESTAMP NOT NULL,
            updated_at TIMESTAMP NOT NULL,
            is_deleted BOOLEAN NOT NULL,
            FOREIGN KEY(scrape_job_id) REFERENCES scrape_jobs(job_id)
        )
    ''')
    cursor.execute('CREATE INDEX ix_companies_city ON companies(city)')
    cursor.execute('CREATE UNIQUE INDEX ix_companies_domain ON companies(domain)')
    cursor.execute('CREATE INDEX ix_companies_fit_score ON companies(fit_score)')
    cursor.execute('CREATE UNIQUE INDEX ix_companies_google_place_id ON companies(google_place_id)')
    cursor.execute('CREATE INDEX ix_companies_is_deleted ON companies(is_deleted)')
    cursor.execute('CREATE INDEX ix_companies_niche ON companies(niche)')
    cursor.execute('CREATE UNIQUE INDEX ix_companies_phone_e164 ON companies(phone_e164)')
    cursor.execute('CREATE INDEX ix_companies_province ON companies(province)')
    cursor.execute('CREATE INDEX ix_companies_status ON companies(status)')
    cursor.execute('CREATE INDEX ix_companies_tier ON companies(tier)')
    cursor.execute('CREATE INDEX ix_companies_tier_score ON companies(tier, fit_score)')
    cursor.execute('CREATE INDEX ix_companies_vat_number ON companies(vat_number)')

    # sequence_steps
    cursor.execute('''
        CREATE TABLE sequence_steps (
            id TEXT PRIMARY KEY,
            sequence_id TEXT NOT NULL,
            step_number INTEGER NOT NULL,
            delay_business_days INTEGER NOT NULL,
            prompt_template_ref TEXT NOT NULL,
            created_at TIMESTAMP NOT NULL,
            updated_at TIMESTAMP NOT NULL,
            is_deleted BOOLEAN NOT NULL,
            FOREIGN KEY(sequence_id) REFERENCES sequences(id)
        )
    ''')
    cursor.execute('CREATE INDEX ix_sequence_steps_is_deleted ON sequence_steps(is_deleted)')
    cursor.execute('CREATE INDEX ix_sequence_steps_sequence_id ON sequence_steps(sequence_id)')

    # activity_log
    cursor.execute('''
        CREATE TABLE activity_log (
            id TEXT PRIMARY KEY,
            company_id TEXT NOT NULL,
            event_type TEXT NOT NULL,
            title TEXT NOT NULL,
            description TEXT,
            metadata_json TEXT,
            created_by TEXT,
            created_at TIMESTAMP NOT NULL,
            updated_at TIMESTAMP NOT NULL,
            FOREIGN KEY(company_id) REFERENCES companies(company_id)
        )
    ''')
    cursor.execute('CREATE INDEX ix_activity_log_company_id ON activity_log(company_id)')
    cursor.execute('CREATE INDEX ix_activity_company_created ON activity_log(company_id, created_at)')

    # contacts
    cursor.execute('''
        CREATE TABLE contacts (
            id TEXT PRIMARY KEY,
            company_id TEXT NOT NULL,
            first_name TEXT,
            last_name TEXT,
            role TEXT,
            is_primary BOOLEAN NOT NULL,
            email TEXT NOT NULL,
            email_type TEXT NOT NULL,
            email_source TEXT NOT NULL,
            email_source_url TEXT,
            email_confidence INTEGER NOT NULL,
            syntax_ok BOOLEAN NOT NULL,
            is_disposable BOOLEAN NOT NULL,
            is_role BOOLEAN NOT NULL,
            mx_found BOOLEAN NOT NULL,
            domain_matches_site BOOLEAN NOT NULL,
            verification_status TEXT NOT NULL,
            verified_at TIMESTAMP,
            bounced BOOLEAN NOT NULL,
            bounce_type TEXT,
            bounced_at TIMESTAMP,
            phone_e164 TEXT,
            is_mobile BOOLEAN NOT NULL,
            unsubscribed BOOLEAN NOT NULL,
            unsubscribed_at TIMESTAMP,
            do_not_contact BOOLEAN NOT NULL,
            suppression_reason TEXT,
            created_at TIMESTAMP NOT NULL,
            updated_at TIMESTAMP NOT NULL,
            is_deleted BOOLEAN NOT NULL,
            FOREIGN KEY(company_id) REFERENCES companies(company_id)
        )
    ''')
    cursor.execute('CREATE INDEX ix_contacts_company_id ON contacts(company_id)')
    cursor.execute('CREATE INDEX ix_contacts_email ON contacts(email)')
    cursor.execute('CREATE INDEX ix_contacts_email_status ON contacts(email, verification_status)')
    cursor.execute('CREATE INDEX ix_contacts_is_deleted ON contacts(is_deleted)')
    cursor.execute('CREATE INDEX ix_contacts_unsubscribed ON contacts(unsubscribed)')
    cursor.execute('CREATE UNIQUE INDEX uq_company_email ON contacts(company_id, email)')

    # email_variants
    cursor.execute('''
        CREATE TABLE email_variants (
            id TEXT PRIMARY KEY,
            sequence_step_id TEXT NOT NULL,
            variant_id TEXT NOT NULL,
            label TEXT NOT NULL,
            subject_template TEXT NOT NULL,
            opener_style TEXT NOT NULL,
            cta_style TEXT NOT NULL,
            active BOOLEAN NOT NULL,
            sends INTEGER NOT NULL,
            replies INTEGER NOT NULL,
            positive_replies INTEGER NOT NULL,
            created_at TIMESTAMP NOT NULL,
            updated_at TIMESTAMP NOT NULL,
            is_deleted BOOLEAN NOT NULL,
            FOREIGN KEY(sequence_step_id) REFERENCES sequence_steps(id)
        )
    ''')
    cursor.execute('CREATE UNIQUE INDEX uq_step_variant ON email_variants(sequence_step_id, variant_id)')
    cursor.execute('CREATE INDEX ix_email_variants_is_deleted ON email_variants(is_deleted)')
    cursor.execute('CREATE INDEX ix_email_variants_sequence_step_id ON email_variants(sequence_step_id)')

    # lead_scores
    cursor.execute('''
        CREATE TABLE lead_scores (
            id TEXT PRIMARY KEY,
            company_id TEXT NOT NULL,
            scored_at TIMESTAMP NOT NULL,
            fit_score INTEGER NOT NULL,
            components_json TEXT NOT NULL,
            scoring_version TEXT NOT NULL,
            created_at TIMESTAMP NOT NULL,
            updated_at TIMESTAMP NOT NULL,
            is_deleted BOOLEAN NOT NULL,
            FOREIGN KEY(company_id) REFERENCES companies(company_id)
        )
    ''')
    cursor.execute('CREATE INDEX ix_lead_scores_company_id ON lead_scores(company_id)')
    cursor.execute('CREATE INDEX ix_lead_scores_is_deleted ON lead_scores(is_deleted)')
    cursor.execute('CREATE INDEX ix_lead_scores_scored_at ON lead_scores(scored_at)')

    # mockups - mockup_id is the PK column name
    cursor.execute('''
        CREATE TABLE mockups (
            mockup_id TEXT PRIMARY KEY,
            company_id TEXT NOT NULL,
            slug TEXT NOT NULL UNIQUE,
            niche_template TEXT NOT NULL,
            generated_at TIMESTAMP NOT NULL,
            expires_at TIMESTAMP NOT NULL,
            status TEXT NOT NULL,
            html_path TEXT NOT NULL,
            visit_count INTEGER NOT NULL,
            first_visit_at TIMESTAMP,
            last_visit_at TIMESTAMP,
            created_at TIMESTAMP NOT NULL,
            updated_at TIMESTAMP NOT NULL,
            is_deleted BOOLEAN NOT NULL,
            FOREIGN KEY(company_id) REFERENCES companies(company_id)
        )
    ''')
    cursor.execute('CREATE INDEX ix_mockups_company_id ON mockups(company_id)')
    cursor.execute('CREATE INDEX ix_mockups_expires_at ON mockups(expires_at)')
    cursor.execute('CREATE INDEX ix_mockups_is_deleted ON mockups(is_deleted)')
    cursor.execute('CREATE UNIQUE INDEX ix_mockups_slug ON mockups(slug)')

    # retainers
    cursor.execute('''
        CREATE TABLE retainers (
            id TEXT PRIMARY KEY,
            company_id TEXT NOT NULL,
            service TEXT NOT NULL,
            monthly_amount_eur REAL NOT NULL,
            start_date TIMESTAMP NOT NULL,
            renewal_date TIMESTAMP NOT NULL,
            status TEXT NOT NULL,
            next_charge_date TIMESTAMP,
            reminders TEXT,
            created_at TIMESTAMP NOT NULL,
            updated_at TIMESTAMP NOT NULL,
            is_deleted BOOLEAN NOT NULL,
            FOREIGN KEY(company_id) REFERENCES companies(company_id)
        )
    ''')
    cursor.execute('CREATE INDEX ix_retainers_company_id ON retainers(company_id)')
    cursor.execute('CREATE INDEX ix_retainers_is_deleted ON retainers(is_deleted)')
    cursor.execute('CREATE INDEX ix_retainers_renewal_date ON retainers(renewal_date)')

    # website_audits
    cursor.execute('''
        CREATE TABLE website_audits (
            id TEXT PRIMARY KEY,
            company_id TEXT NOT NULL,
            audited_at TIMESTAMP NOT NULL,
            reachable BOOLEAN NOT NULL,
            final_url TEXT,
            http_status INTEGER,
            https_present BOOLEAN NOT NULL,
            ttfb_ms INTEGER,
            page_weight_kb INTEGER,
            request_count INTEGER,
            has_viewport_meta BOOLEAN NOT NULL,
            mobile_friendly_guess BOOLEAN NOT NULL,
            responsive_signals BOOLEAN NOT NULL,
            uses_tables_for_layout BOOLEAN NOT NULL,
            uses_flash_or_obsolete_tech BOOLEAN NOT NULL,
            cms_detected TEXT,
            cms_version_outdated BOOLEAN NOT NULL,
            builder_detected TEXT,
            copyright_year_found INTEGER,
            last_modified_hint TEXT,
            has_title BOOLEAN NOT NULL,
            has_meta_description BOOLEAN NOT NULL,
            has_h1 BOOLEAN NOT NULL,
            has_contact_form BOOLEAN NOT NULL,
            has_booking_or_ecommerce BOOLEAN NOT NULL,
            has_phone_click_to_call BOOLEAN NOT NULL,
            has_whatsapp_link BOOLEAN NOT NULL,
            has_schema_org BOOLEAN NOT NULL,
            broken_links_sample_count INTEGER NOT NULL,
            site_quality_score INTEGER NOT NULL,
            weakness_tags TEXT,
            audit_notes TEXT,
            created_at TIMESTAMP NOT NULL,
            updated_at TIMESTAMP NOT NULL,
            is_deleted BOOLEAN NOT NULL,
            FOREIGN KEY(company_id) REFERENCES companies(company_id)
        )
    ''')
    cursor.execute('CREATE INDEX ix_audits_company_audited ON website_audits(company_id, audited_at)')
    cursor.execute('CREATE INDEX ix_website_audits_audited_at ON website_audits(audited_at)')
    cursor.execute('CREATE INDEX ix_website_audits_company_id ON website_audits(company_id)')
    cursor.execute('CREATE INDEX ix_website_audits_is_deleted ON website_audits(is_deleted)')

    # deals
    cursor.execute('''
        CREATE TABLE deals (
            id TEXT PRIMARY KEY,
            company_id TEXT NOT NULL,
            contact_id TEXT,
            stage TEXT NOT NULL,
            value_eur REAL,
            services_json TEXT NOT NULL,
            source_campaign_id TEXT,
            opened_at TIMESTAMP NOT NULL,
            expected_close_date TIMESTAMP,
            closed_at TIMESTAMP,
            lost_reason TEXT,
            notes TEXT,
            created_at TIMESTAMP NOT NULL,
            updated_at TIMESTAMP NOT NULL,
            is_deleted BOOLEAN NOT NULL,
            FOREIGN KEY(company_id) REFERENCES companies(company_id),
            FOREIGN KEY(contact_id) REFERENCES contacts(id),
            FOREIGN KEY(source_campaign_id) REFERENCES campaigns(id)
        )
    ''')
    cursor.execute('CREATE INDEX ix_deals_company_id ON deals(company_id)')
    cursor.execute('CREATE INDEX ix_deals_is_deleted ON deals(is_deleted)')
    cursor.execute('CREATE INDEX ix_deals_stage ON deals(stage)')

    # inbound_messages
    cursor.execute('''
        CREATE TABLE inbound_messages (
            id TEXT PRIMARY KEY,
            message_id TEXT NOT NULL UNIQUE,
            matched_company_id TEXT,
            matched_contact_id TEXT,
            in_reply_to TEXT,
            references_header TEXT,
            from_email TEXT NOT NULL,
            subject TEXT NOT NULL,
            body_text TEXT NOT NULL,
            body_en TEXT NOT NULL,
            received_at TIMESTAMP NOT NULL,
            is_auto_reply BOOLEAN NOT NULL,
            is_bounce_dsn BOOLEAN NOT NULL,
            classification TEXT NOT NULL,
            classification_confidence REAL NOT NULL,
            handled BOOLEAN NOT NULL,
            suggested_reply_it TEXT,
            suggested_reply_en TEXT,
            created_at TIMESTAMP NOT NULL,
            updated_at TIMESTAMP NOT NULL,
            is_deleted BOOLEAN NOT NULL,
            FOREIGN KEY(matched_company_id) REFERENCES companies(company_id),
            FOREIGN KEY(matched_contact_id) REFERENCES contacts(id)
        )
    ''')
    cursor.execute('CREATE INDEX ix_inbound_messages_classification ON inbound_messages(classification)')
    cursor.execute('CREATE INDEX ix_inbound_messages_from_email ON inbound_messages(from_email)')
    cursor.execute('CREATE INDEX ix_inbound_messages_in_reply_to ON inbound_messages(in_reply_to)')
    cursor.execute('CREATE INDEX ix_inbound_messages_is_deleted ON inbound_messages(is_deleted)')
    cursor.execute('CREATE INDEX ix_inbound_messages_matched_company_id ON inbound_messages(matched_company_id)')
    cursor.execute('CREATE UNIQUE INDEX ix_inbound_messages_message_id ON inbound_messages(message_id)')
    cursor.execute('CREATE INDEX ix_inbound_messages_received_at ON inbound_messages(received_at)')

    # mockup_visits - visit_id is the PK column name
    cursor.execute('''
        CREATE TABLE mockup_visits (
            visit_id TEXT PRIMARY KEY,
            mockup_id TEXT NOT NULL,
            variant_id TEXT,
            visited_at TIMESTAMP NOT NULL,
            ip_hash TEXT NOT NULL,
            ua_class TEXT,
            created_at TIMESTAMP NOT NULL,
            updated_at TIMESTAMP NOT NULL,
            FOREIGN KEY(mockup_id) REFERENCES mockups(mockup_id),
            FOREIGN KEY(variant_id) REFERENCES mockup_variants(variant_id) ON DELETE SET NULL
        )
    ''')
    cursor.execute('CREATE INDEX ix_mockup_visits_mockup_id ON mockup_visits(mockup_id)')
    cursor.execute('CREATE INDEX ix_mockup_visits_visited_at ON mockup_visits(visited_at)')
    cursor.execute('CREATE INDEX ix_mockup_visits_variant_id ON mockup_visits(variant_id)')

    # outbound_messages
    cursor.execute('''
        CREATE TABLE outbound_messages (
            id TEXT PRIMARY KEY,
            message_id TEXT NOT NULL UNIQUE,
            company_id TEXT NOT NULL,
            contact_id TEXT NOT NULL,
            campaign_id TEXT,
            sequence_step INTEGER NOT NULL,
            variant_id TEXT,
            status TEXT NOT NULL,
            subject_it TEXT NOT NULL,
            body_it TEXT NOT NULL,
            body_en TEXT NOT NULL,
            qa_passed BOOLEAN NOT NULL,
            qa_report_json TEXT,
            llm_provider TEXT,
            llm_model TEXT,
            scheduled_for TIMESTAMP,
            sent_at TIMESTAMP,
            smtp_response TEXT,
            in_reply_to TEXT,
            references_header TEXT,
            mockup_url TEXT,
            created_at TIMESTAMP NOT NULL,
            updated_at TIMESTAMP NOT NULL,
            is_deleted BOOLEAN NOT NULL,
            FOREIGN KEY(campaign_id) REFERENCES campaigns(id),
            FOREIGN KEY(company_id) REFERENCES companies(company_id),
            FOREIGN KEY(contact_id) REFERENCES contacts(id)
        )
    ''')
    cursor.execute('CREATE INDEX ix_outbound_messages_company_id ON outbound_messages(company_id)')
    cursor.execute('CREATE INDEX ix_outbound_messages_contact_id ON outbound_messages(contact_id)')
    cursor.execute('CREATE INDEX ix_outbound_messages_is_deleted ON outbound_messages(is_deleted)')
    cursor.execute('CREATE UNIQUE INDEX ix_outbound_messages_message_id ON outbound_messages(message_id)')
    cursor.execute('CREATE INDEX ix_outbound_messages_status ON outbound_messages(status)')

    # deal_stage_history
    cursor.execute('''
        CREATE TABLE deal_stage_history (
            id TEXT PRIMARY KEY,
            deal_id TEXT NOT NULL,
            stage TEXT NOT NULL,
            changed_at TIMESTAMP NOT NULL,
            notes TEXT
        )
    ''')
    cursor.execute('CREATE INDEX ix_deal_stage_history_deal_id ON deal_stage_history(deal_id)')

    # projects
    cursor.execute('''
        CREATE TABLE projects (
            id TEXT PRIMARY KEY,
            deal_id TEXT NOT NULL,
            company_id TEXT NOT NULL,
            name TEXT NOT NULL,
            status TEXT NOT NULL,
            start_date TIMESTAMP,
            due_date TIMESTAMP,
            delivered_at TIMESTAMP,
            domain_name TEXT,
            hosting_notes TEXT,
            credentials_ref TEXT,
            created_at TIMESTAMP NOT NULL,
            updated_at TIMESTAMP NOT NULL,
            is_deleted BOOLEAN NOT NULL,
            FOREIGN KEY(company_id) REFERENCES companies(company_id),
            FOREIGN KEY(deal_id) REFERENCES deals(id)
        )
    ''')
    cursor.execute('CREATE INDEX ix_projects_company_id ON projects(company_id)')
    cursor.execute('CREATE INDEX ix_projects_deal_id ON projects(deal_id)')
    cursor.execute('CREATE INDEX ix_projects_is_deleted ON projects(is_deleted)')
    cursor.execute('CREATE INDEX ix_projects_status ON projects(status)')

    # payments
    cursor.execute('''
        CREATE TABLE payments (
            id TEXT PRIMARY KEY,
            project_id TEXT,
            deal_id TEXT,
            kind TEXT NOT NULL,
            amount_eur REAL NOT NULL,
            due_date TIMESTAMP NOT NULL,
            paid_at TIMESTAMP,
            method TEXT,
            status TEXT NOT NULL,
            invoice_ref TEXT,
            created_at TIMESTAMP NOT NULL,
            updated_at TIMESTAMP NOT NULL,
            is_deleted BOOLEAN NOT NULL,
            FOREIGN KEY(deal_id) REFERENCES deals(id),
            FOREIGN KEY(project_id) REFERENCES projects(id)
        )
    ''')
    cursor.execute('CREATE INDEX ix_payments_deal_id ON payments(deal_id)')
    cursor.execute('CREATE INDEX ix_payments_due_date ON payments(due_date)')
    cursor.execute('CREATE INDEX ix_payments_is_deleted ON payments(is_deleted)')
    cursor.execute('CREATE INDEX ix_payments_project_id ON payments(project_id)')
    cursor.execute('CREATE INDEX ix_payments_status ON payments(status)')

    # project_milestones
    cursor.execute('''
        CREATE TABLE project_milestones (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL,
            milestone TEXT NOT NULL,
            due_date TIMESTAMP,
            done_at TIMESTAMP,
            deliverable_link TEXT,
            notes TEXT
        )
    ''')
    cursor.execute('CREATE INDEX ix_project_milestones_project_id ON project_milestones(project_id)')

    print("All base tables created!")

    # === ADD USERS AND SESSIONS TABLES ===
    print("Creating users and sessions tables...")

    # users
    cursor.execute('''
        CREATE TABLE users (
            id TEXT PRIMARY KEY,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            full_name TEXT,
            is_active BOOLEAN NOT NULL,
            is_admin BOOLEAN NOT NULL,
            totp_secret TEXT,
            totp_enabled BOOLEAN NOT NULL,
            last_login_at TIMESTAMP,
            failed_login_attempts INTEGER NOT NULL,
            locked_until TIMESTAMP,
            is_deleted BOOLEAN NOT NULL,
            created_at TIMESTAMP NOT NULL,
            updated_at TIMESTAMP NOT NULL
        )
    ''')
    cursor.execute('CREATE UNIQUE INDEX ix_users_email ON users(email)')
    cursor.execute('CREATE INDEX ix_users_is_deleted ON users(is_deleted)')

    # user_sessions (renamed from sessions)
    cursor.execute('''
        CREATE TABLE user_sessions (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            session_token TEXT NOT NULL UNIQUE,
            expires_at TIMESTAMP NOT NULL,
            ip_address TEXT,
            user_agent TEXT,
            is_revoked BOOLEAN NOT NULL,
            created_at TIMESTAMP NOT NULL,
            updated_at TIMESTAMP NOT NULL
        )
    ''')
    cursor.execute('CREATE INDEX ix_user_sessions_user_id ON user_sessions(user_id)')
    cursor.execute('CREATE UNIQUE INDEX ix_user_sessions_session_token ON user_sessions(session_token)')
    cursor.execute('CREATE INDEX ix_user_sessions_expires_at ON user_sessions(expires_at)')

    # === PHASE 3: MOCKUP WORKFLOW TABLES ===
    print("Creating mockup workflow tables...")

    # mockup_variants
    cursor.execute('''
        CREATE TABLE mockup_variants (
            variant_id TEXT PRIMARY KEY,
            mockup_id TEXT NOT NULL,
            name TEXT NOT NULL,
            html_path TEXT NOT NULL,
            changes_json TEXT,
            is_winner BOOLEAN NOT NULL DEFAULT 0,
            visit_count INTEGER NOT NULL DEFAULT 0,
            conversion_count INTEGER NOT NULL DEFAULT 0,
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(mockup_id) REFERENCES mockups(mockup_id) ON DELETE CASCADE,
            UNIQUE(mockup_id, name)
        )
    ''')
    cursor.execute('CREATE INDEX ix_mockup_variants_mockup_id ON mockup_variants(mockup_id)')

    # mockup_approvals
    cursor.execute('''
        CREATE TABLE mockup_approvals (
            approval_id TEXT PRIMARY KEY,
            mockup_id TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            requested_by TEXT,
            reviewed_by TEXT,
            reviewed_at TIMESTAMP,
            feedback TEXT,
            requested_changes TEXT,
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(mockup_id) REFERENCES mockups(mockup_id) ON DELETE CASCADE,
            FOREIGN KEY(requested_by) REFERENCES users(id) ON DELETE SET NULL,
            FOREIGN KEY(reviewed_by) REFERENCES users(id) ON DELETE SET NULL
        )
    ''')
    cursor.execute('CREATE INDEX ix_mockup_approvals_mockup_id ON mockup_approvals(mockup_id)')

    print("All tables created!")

    # === ALEMBIC VERSION ===
    cursor.execute('''
        CREATE TABLE alembic_version (
            version_num VARCHAR(32) NOT NULL
        )
    ''')
    cursor.execute("INSERT INTO alembic_version (version_num) VALUES ('add_mockup_workflow_tables')")

    conn.commit()
    conn.close()
    print(f"Database created at {DB_PATH}")

if __name__ == "__main__":
    create_database()