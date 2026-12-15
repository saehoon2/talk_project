-- auth 스키마의 사용자 표. auth_user 계정으로 실행한다 (search_path = auth).
CREATE TABLE IF NOT EXISTS users (
    username      TEXT PRIMARY KEY,
    display_name  TEXT NOT NULL,
    role          TEXT NOT NULL
                  CHECK (role IN ('employee', 'team_lead', 'finance', 'admin', 'demo')),
    dept          TEXT NOT NULL,
    password_hash TEXT NOT NULL,          -- 비밀번호 자체가 아니라 Argon2id 해시
    is_active     BOOLEAN NOT NULL DEFAULT TRUE,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
