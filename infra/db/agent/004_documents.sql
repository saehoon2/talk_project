-- agent_user로 실행한다. 결재 문서(v1.1): 결재가 끝난 청구 하나에 문서 하나, 추가만 된다
CREATE TABLE IF NOT EXISTS approval_documents (
    doc_no     TEXT PRIMARY KEY,
    claim_no   TEXT NOT NULL UNIQUE REFERENCES expense_claims (claim_no),
    claim      JSONB NOT NULL,          -- 문서를 만들 때의 확정값 (청구·이력)
    dept       TEXT NOT NULL,           -- 검색용으로 따로 꺼내 둔 칸
    category   TEXT NOT NULL,
    status     TEXT NOT NULL CHECK (status IN ('approved', 'rejected')),
    decided_at TIMESTAMPTZ NOT NULL,
    sha256     TEXT NOT NULL,
    pdf        BYTEA NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS approval_documents_search_idx
    ON approval_documents (decided_at, dept, category, status);

-- 003에서 만든 forbid_change 함수를 그대로 쓴다: 고치거나 지우려 하면 DB가 거절한다
DROP TRIGGER IF EXISTS approval_documents_append_only ON approval_documents;
CREATE TRIGGER approval_documents_append_only
    BEFORE UPDATE OR DELETE ON approval_documents
    FOR EACH ROW EXECUTE FUNCTION forbid_change();
