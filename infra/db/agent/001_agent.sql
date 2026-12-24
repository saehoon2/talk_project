-- agent_user로 실행한다 (agent 스키마)
CREATE TABLE IF NOT EXISTS audit_log (
    id         BIGSERIAL PRIMARY KEY,
    request_id TEXT NOT NULL,
    user_id    TEXT NOT NULL,
    role       TEXT NOT NULL,
    tool       TEXT NOT NULL,
    level      SMALLINT,
    decision   TEXT NOT NULL,
    reason     TEXT NOT NULL,
    args       JSONB NOT NULL,
    at         TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS audit_log_user_idx ON audit_log (user_id, at DESC);

CREATE TABLE IF NOT EXISTS pending_actions (
    action_id  TEXT PRIMARY KEY,
    user_id    TEXT NOT NULL,
    tool       TEXT NOT NULL,
    args       JSONB NOT NULL,
    decision   TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
