-- messaging_user로 실행한다 (messaging 스키마에 만들어진다)
CREATE TABLE IF NOT EXISTS conversations (
    id         BIGSERIAL PRIMARY KEY,
    user_a     TEXT NOT NULL,
    user_b     TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (user_a < user_b),
    UNIQUE (user_a, user_b)
);

CREATE TABLE IF NOT EXISTS messages (
    id              BIGSERIAL PRIMARY KEY,
    conversation_id BIGINT NOT NULL REFERENCES conversations (id),
    sender          TEXT NOT NULL,
    body            TEXT NOT NULL,
    client_id       TEXT NOT NULL,
    sent_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (sender, client_id)
);

CREATE INDEX IF NOT EXISTS messages_conversation_idx ON messages (conversation_id, id DESC);

CREATE TABLE IF NOT EXISTS read_marks (
    conversation_id BIGINT NOT NULL REFERENCES conversations (id),
    username        TEXT NOT NULL,
    up_to           BIGINT NOT NULL DEFAULT 0,
    PRIMARY KEY (conversation_id, username)
);
