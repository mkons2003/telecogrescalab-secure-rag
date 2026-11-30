-- Stage testers. audit_logs stays append-only; the rating is a new row
-- that points at the call. One rating per call, by the person who asked.

ALTER TABLE audit_logs ADD COLUMN IF NOT EXISTS tester_email VARCHAR(255);

COMMENT ON COLUMN audit_logs.tester_email IS
    'Google account of the stage tester. The role used for the grant is still user_id.';

CREATE INDEX IF NOT EXISTS idx_audit_tester ON audit_logs(tester_email);

CREATE TABLE IF NOT EXISTS response_feedback (
    feedback_id  BIGSERIAL PRIMARY KEY,
    log_id       BIGINT NOT NULL UNIQUE REFERENCES audit_logs(log_id),
    tester_email VARCHAR(255) NOT NULL,
    verdict      VARCHAR(32) NOT NULL CHECK (
        verdict IN ('correct', 'incorrect', 'incomplete', 'unknown', 'leak')
    ),
    comment      TEXT,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

COMMENT ON TABLE response_feedback IS
    'Tester rating of one audited answer. incorrect = false claim; unknown = the model abstained and does not count against it; leak = a role saw a document it should not.';
