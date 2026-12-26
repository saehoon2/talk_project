"""관리자 화면에서 웹 포털과 업무도우미 서버가 주고받는 형식 — 감사 로그."""

from datetime import datetime

from pydantic import BaseModel


class AuditRow(BaseModel):
    request_id: str
    user_id: str
    role: str
    tool: str
    level: int | None
    decision: str
    reason: str
    at: datetime
