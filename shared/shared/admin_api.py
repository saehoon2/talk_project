"""관리자 화면에서 웹 포털과 업무도우미 서버가 주고받는 형식 — 감사 로그와 결재 문서함."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field


class AuditRow(BaseModel):
    request_id: str
    user_id: str
    role: str
    tool: str
    level: int | None
    decision: str
    reason: str
    at: datetime


class DocumentRow(BaseModel):
    doc_no: str  # 결재 문서 번호 (예: DOC-0001)
    claim_no: str
    user_id: str
    dept: str
    category: str
    category_name: str
    amount: int
    status: Literal["approved", "rejected"]  # 결재가 끝난 청구만 문서가 된다
    decided_at: datetime
    sha256: str  # PDF의 지문. 감사 로그에도 같은 값이 남는다


class DocumentQuery(BaseModel):
    """결재 문서함 검색 조건. 비워 둔 칸은 조건으로 쓰지 않는다."""

    date_from: date | None = None
    date_to: date | None = None
    dept: str = Field(default="", max_length=30)
    category: str = Field(default="", max_length=30)
    status: Literal["", "approved", "rejected"] = ""
