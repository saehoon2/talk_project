"""감사 로그. 누가, 언제, 어떤 도구를, 몇 등급으로, 어떤 결과로 실행했는지 남긴다(추가만)."""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol


@dataclass(frozen=True)
class AuditRecord:
    request_id: str
    user_id: str
    role: str
    tool: str
    level: int | None  # 등록되지 않은 도구를 요청한 경우 None
    decision: str
    reason: str
    args: dict[str, Any]  # 개인정보를 가린 입력값
    at: datetime = field(default_factory=lambda: datetime.now(UTC))


class AuditLog(Protocol):
    def write(self, record: AuditRecord) -> None: ...


class AuditReader(Protocol):
    """관리자 화면용 읽기 창구. 쓰기(AuditLog)와 나눠, 읽기만 필요한 곳은 이것만 받는다."""

    def recent(
        self, limit: int = 100, user_id: str = "", decision: str = ""
    ) -> list[AuditRecord]: ...


class MemoryAuditLog:
    """테스트·연습용. 서버를 끄면 기록이 사라진다."""

    def __init__(self) -> None:
        self.records: list[AuditRecord] = []

    def write(self, record: AuditRecord) -> None:
        self.records.append(record)

    def recent(self, limit: int = 100, user_id: str = "", decision: str = "") -> list[AuditRecord]:
        found = [
            r
            for r in self.records
            if (not user_id or r.user_id == user_id) and (not decision or r.decision == decision)
        ]
        return list(reversed(found))[:limit]  # 최근 것부터
