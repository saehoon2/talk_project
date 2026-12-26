-- agent_user로 실행한다. 일괄 출력 기록: 누가, 어떤 조건으로, 어떤 문서를, 어떤 형식으로 내려받았나
CREATE TABLE IF NOT EXISTS document_exports (
    id      BIGSERIAL PRIMARY KEY,
    actor   TEXT NOT NULL,
    role    TEXT NOT NULL,
    filters JSONB NOT NULL,
    doc_nos TEXT[] NOT NULL,
    fmt     TEXT NOT NULL,
    sha256  TEXT NOT NULL,
    at      TIMESTAMPTZ NOT NULL
);

DROP TRIGGER IF EXISTS document_exports_append_only ON document_exports;
CREATE TRIGGER document_exports_append_only
    BEFORE UPDATE OR DELETE ON document_exports
    FOR EACH ROW EXECUTE FUNCTION forbid_change();
