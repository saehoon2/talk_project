-- agent_user로 실행한다. 감사 로그도 결재 이력처럼 추가만 된다 (보안규정 제8조). 여러 번 실행해도 된다
DROP TRIGGER IF EXISTS audit_log_append_only ON audit_log;
CREATE TRIGGER audit_log_append_only
    BEFORE UPDATE OR DELETE ON audit_log
    FOR EACH ROW EXECUTE FUNCTION forbid_change();
