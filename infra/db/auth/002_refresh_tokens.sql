-- auth_user로 실행한다 (auth 스키마). 토큰 자체가 아니라 SHA-256 해시만 저장한다
CREATE TABLE IF NOT EXISTS refresh_tokens (
    token_hash TEXT PRIMARY KEY,
    username   TEXT NOT NULL REFERENCES users (username),
    expires_at BIGINT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS refresh_tokens_username_idx ON refresh_tokens (username);
