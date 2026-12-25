-- agent_user로 실행한다. 경비 청구와 결재 이력
CREATE TABLE IF NOT EXISTS expense_claims (
    id         BIGSERIAL PRIMARY KEY,
    claim_no   TEXT GENERATED ALWAYS AS ('EX-' || lpad(id::text, 4, '0')) STORED UNIQUE,
    user_id    TEXT NOT NULL,
    dept       TEXT NOT NULL,
    category   TEXT NOT NULL,
    amount     INTEGER NOT NULL CHECK (amount > 0),
    receipt_id TEXT NOT NULL,
    exception  BOOLEAN NOT NULL,
    reason     TEXT NOT NULL,
    status     TEXT NOT NULL CHECK (status IN ('submitted', 'finance_review', 'approved', 'rejected')),
    version    INTEGER NOT NULL DEFAULT 1,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (user_id, receipt_id)
);

CREATE TABLE IF NOT EXISTS approval_history (
    id          BIGSERIAL PRIMARY KEY,
    claim_no    TEXT NOT NULL REFERENCES expense_claims (claim_no),
    action      TEXT NOT NULL,
    actor       TEXT NOT NULL,
    from_status TEXT NOT NULL,
    to_status   TEXT NOT NULL,
    comment     TEXT NOT NULL,
    at          TIMESTAMPTZ NOT NULL
);

-- 결재 이력은 추가만 된다: 고치거나 지우려 하면 DB가 거절한다 (코드에 실수가 있어도)
CREATE OR REPLACE FUNCTION forbid_change() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION '% 표는 고치거나 지울 수 없습니다', TG_TABLE_NAME;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS approval_history_append_only ON approval_history;
CREATE TRIGGER approval_history_append_only
    BEFORE UPDATE OR DELETE ON approval_history
    FOR EACH ROW EXECUTE FUNCTION forbid_change();
