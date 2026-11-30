-- Kapo chat: one room everyone shares, plus a private room per pair.

CREATE TABLE IF NOT EXISTS stage_messages (
    message_id   BIGSERIAL PRIMARY KEY,
    room         VARCHAR(600) NOT NULL,
    sender_email VARCHAR(255) NOT NULL,
    body         TEXT NOT NULL,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_stage_messages_room
    ON stage_messages (room, message_id);

-- A kapo can drop a private chat from their list without deleting the messages.
CREATE TABLE IF NOT EXISTS stage_chat_hidden (
    tester_email VARCHAR(255) NOT NULL,
    room         VARCHAR(600) NOT NULL,
    hidden_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (tester_email, room)
);
