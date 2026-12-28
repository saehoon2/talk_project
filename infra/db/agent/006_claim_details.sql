-- agent_user로 실행한다. 청구 상세(영수증·한도 검사 결과)와 '보완 요청' 상태. 여러 번 실행해도 된다
ALTER TABLE expense_claims ADD COLUMN IF NOT EXISTS details JSONB NOT NULL DEFAULT '{}';
ALTER TABLE expense_claims DROP CONSTRAINT IF EXISTS expense_claims_status_check;
ALTER TABLE expense_claims ADD CONSTRAINT expense_claims_status_check
    CHECK (status IN ('submitted', 'finance_review', 'needs_fix', 'approved', 'rejected'));
