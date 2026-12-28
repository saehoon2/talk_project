-- agent_user로 실행한다. 반려된 영수증은 고쳐서 다시 청구할 수 있게 한다.
-- 같은 영수증을 두 번 청구하지 못하는 규칙은 반려되지 않은 청구에만 건다.
CREATE UNIQUE INDEX IF NOT EXISTS expense_claims_live_receipt_idx
    ON expense_claims (user_id, receipt_id) WHERE status <> 'rejected';
ALTER TABLE expense_claims DROP CONSTRAINT IF EXISTS expense_claims_user_id_receipt_id_key;
