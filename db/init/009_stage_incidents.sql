-- Manual reports from stage testers. Separate from the answer rating:
-- a DNI left in a document, or anything else a person wants a human to look at.

CREATE TABLE IF NOT EXISTS stage_incidents (
    incident_id   BIGSERIAL PRIMARY KEY,
    tester_email  VARCHAR(255) NOT NULL,
    tester_name   VARCHAR(80),
    role_name     VARCHAR(64),
    audit_id      BIGINT REFERENCES audit_logs(log_id),
    document_id   UUID,
    filename      TEXT,
    kind          VARCHAR(32) NOT NULL CHECK (kind IN ('dni', 'leak', 'other')),
    detail        TEXT NOT NULL,
    status        VARCHAR(16) NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'reviewed')),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_incidents_status ON stage_incidents(status, created_at DESC);
