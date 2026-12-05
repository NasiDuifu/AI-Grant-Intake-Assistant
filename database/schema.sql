-- =========================================================
-- Grant Intake & Readiness Assistant - database schema
-- =========================================================
-- Safe to run more than once, on an empty database or on one created from
-- the older Oct 10 schema. It only adds what is missing and never drops data.
--
--   psql -U postgres -d grant_db -f database/schema.sql
--
-- A row in intake_requests is one SUBMITTED request. Requests in progress
-- live only in server memory and are written here by the submit action.
-- =========================================================

BEGIN;

-- ---------------------------------------------------------
-- 1. Submitted request: one column per intake field of the JSON template
-- ---------------------------------------------------------
CREATE TABLE IF NOT EXISTS intake_requests (
    id                          SERIAL PRIMARY KEY,

    requesting_division         TEXT,
    project_point_of_contact    TEXT,
    project_name                TEXT,
    request_type                TEXT
        CHECK (request_type IN ('equipment', 'technology', 'training', 'program', 'personnel', 'other')),

    operational_problem         TEXT,
    current_state               TEXT,
    proposed_solution           TEXT,
    project_description         TEXT,
    population_impacted         TEXT,
    public_safety_impact        TEXT,
    supporting_data             TEXT,
    implementation_timeline     TEXT,
    sustainability_plan         TEXT,
    recurring_costs_description TEXT,
    procurement_dependencies    TEXT,
    existing_funding_context    TEXT,

    total_funding_requested     NUMERIC(12,2),

    created_at                  TIMESTAMP NOT NULL DEFAULT now(),
    updated_at                  TIMESTAMP NOT NULL DEFAULT now()
);

-- Submission columns. Added separately so an existing table gets them too.

-- One row per browser session: a repeated submit updates the same row.
ALTER TABLE intake_requests ADD COLUMN IF NOT EXISTS session_id      TEXT;

-- Set by the save code only, never from a prompt or a model.
ALTER TABLE intake_requests ADD COLUMN IF NOT EXISTS status          TEXT NOT NULL DEFAULT 'submitted';

-- Readiness score at the moment of submission, from 0 to 1.
ALTER TABLE intake_requests ADD COLUMN IF NOT EXISTS readiness_score NUMERIC(3,2) NOT NULL DEFAULT 0;
ALTER TABLE intake_requests ALTER COLUMN readiness_score DROP DEFAULT;

ALTER TABLE intake_requests ADD COLUMN IF NOT EXISTS submitted_at    TIMESTAMP NOT NULL DEFAULT now();

-- Grant proposal package (.docx). Empty until the package is generated.
ALTER TABLE intake_requests ADD COLUMN IF NOT EXISTS package         BYTEA;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'intake_requests_session_id_key') THEN
        ALTER TABLE intake_requests ADD CONSTRAINT intake_requests_session_id_key UNIQUE (session_id);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'intake_requests_status_check') THEN
        ALTER TABLE intake_requests ADD CONSTRAINT intake_requests_status_check
            CHECK (status IN ('submitted'));
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'intake_requests_readiness_score_check') THEN
        ALTER TABLE intake_requests ADD CONSTRAINT intake_requests_readiness_score_check
            CHECK (readiness_score >= 0 AND readiness_score <= 1);
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_intake_requests_submitted_at ON intake_requests(submitted_at DESC);

-- ---------------------------------------------------------
-- 2. Goals / objectives / tasks / action steps
-- ---------------------------------------------------------
CREATE TABLE IF NOT EXISTS goals (
    id                  SERIAL PRIMARY KEY,
    intake_id           INTEGER NOT NULL REFERENCES intake_requests(id) ON DELETE CASCADE,

    level               TEXT
        CHECK (level IN ('goal', 'objective', 'task', 'action_step')),
    description         TEXT,

    is_measurable       BOOLEAN,
    target_metric       TEXT,
    target_date         TEXT,
    responsible_party   TEXT,

    created_at          TIMESTAMP NOT NULL DEFAULT now()
);

-- A column of earlier versions of this file that nothing used (the number from NuExtract is not a
-- row id). Removed from databases that still have it; safe to run again.
ALTER TABLE goals DROP COLUMN IF EXISTS parent_id;

-- ---------------------------------------------------------
-- 3. Budget line items
-- ---------------------------------------------------------
CREATE TABLE IF NOT EXISTS budget (
    id                          SERIAL PRIMARY KEY,
    intake_id                   INTEGER NOT NULL REFERENCES intake_requests(id) ON DELETE CASCADE,

    category                    TEXT
        CHECK (category IN (
            'personnel', 'fringe_benefits', 'travel', 'equipment',
            'supplies', 'construction', 'consultants_contracts',
            'other', 'indirect_costs'
        )),

    item_description            TEXT,
    quantity                    NUMERIC(10,2),
    unit_cost                   NUMERIC(12,2),
    total_cost                  NUMERIC(12,2),
    calculation_method          TEXT,
    justification               TEXT,

    is_nonexpendable_equipment BOOLEAN,
    useful_life_years          NUMERIC(4,1),
    procurement_method         TEXT,
    daily_rate                 NUMERIC(10,2),

    created_at                 TIMESTAMP NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------
-- 4. Partners
-- ---------------------------------------------------------
CREATE TABLE IF NOT EXISTS partners (
    id           SERIAL PRIMARY KEY,
    intake_id    INTEGER NOT NULL REFERENCES intake_requests(id) ON DELETE CASCADE,

    name         TEXT,
    role         TEXT,

    created_at   TIMESTAMP NOT NULL DEFAULT now()
);

-- A request can be submitted while incomplete, so a partly filled item
-- (for example a budget item with no category yet) must still save.
-- Unknown stays NULL instead of being stored as FALSE.
ALTER TABLE goals    ALTER COLUMN level            DROP NOT NULL;
ALTER TABLE goals    ALTER COLUMN description      DROP NOT NULL;
ALTER TABLE goals    ALTER COLUMN is_measurable    DROP DEFAULT;
ALTER TABLE budget   ALTER COLUMN category         DROP NOT NULL;
ALTER TABLE budget   ALTER COLUMN item_description DROP NOT NULL;
ALTER TABLE partners ALTER COLUMN name             DROP NOT NULL;

CREATE INDEX IF NOT EXISTS idx_goals_intake    ON goals(intake_id);
CREATE INDEX IF NOT EXISTS idx_budget_intake   ON budget(intake_id);
CREATE INDEX IF NOT EXISTS idx_partners_intake ON partners(intake_id);

COMMIT;
