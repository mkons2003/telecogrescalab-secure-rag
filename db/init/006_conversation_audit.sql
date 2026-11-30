-- Follow-up turns in a chat thread. The row stays append-only; these columns
-- only group which questions belong together. Grants are still per call.

ALTER TABLE audit_logs ADD COLUMN IF NOT EXISTS conversation_id VARCHAR(64);
ALTER TABLE audit_logs ADD COLUMN IF NOT EXISTS conversation_turn INT;

CREATE INDEX IF NOT EXISTS idx_audit_conversation
    ON audit_logs (conversation_id);

COMMENT ON COLUMN audit_logs.conversation_id IS
    'Client-generated thread id. Empty/NULL means a standalone turn.';
COMMENT ON COLUMN audit_logs.conversation_turn IS
    '1-based index of this question inside the thread.';
