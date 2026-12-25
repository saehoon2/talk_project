-- agent_user로 실행한다. vector 확장은 관리자가 먼저 만들어 둔다 (CREATE EXTENSION vector)
CREATE TABLE IF NOT EXISTS policy_chunks (
    id        BIGSERIAL PRIMARY KEY,
    doc       TEXT NOT NULL,
    article   TEXT NOT NULL,
    title     TEXT NOT NULL,
    body      TEXT NOT NULL,
    embedder  TEXT NOT NULL,
    embedding vector NOT NULL
);
