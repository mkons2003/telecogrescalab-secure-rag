-- Display name and optional photo for the stage ranking.

CREATE TABLE IF NOT EXISTS stage_profiles (
    tester_email VARCHAR(255) PRIMARY KEY,
    display_name VARCHAR(80) NOT NULL,
    photo_name   VARCHAR(64),
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- A false report costs points on the ranking.
ALTER TABLE stage_incidents DROP CONSTRAINT IF EXISTS stage_incidents_status_check;
ALTER TABLE stage_incidents ADD CONSTRAINT stage_incidents_status_check
    CHECK (status IN ('open', 'reviewed', 'false'));
