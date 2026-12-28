"""경비 청구와 결재 이력의 저장소. 상태를 바꿀 때는 버전 번호가 맞아야 한다(낙관적 락)."""

from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Any, Literal, Protocol

Status = Literal["submitted", "finance_review", "needs_fix", "approved", "rejected"]
STATUS_NAMES: dict[str, str] = {
    "submitted": "팀장 결재 대기",
    "finance_review": "재무 심사 대기",
    "needs_fix": "보완 요청",
    "approved": "승인 완료",
    "rejected": "반려",
}


@dataclass(frozen=True)
class Claim:
    claim_no: str  # 사람이 부르는 번호 (예: EX-0001)
    user_id: str
    dept: str
    category: str
    amount: int
    receipt_id: str
    exception: bool  # 한도 초과 예외 요청인가 (그러면 재무 심사를 한 번 더 거친다)
    reason: str
    status: Status = "submitted"
    version: int = 1  # 바뀔 때마다 1씩 커진다
    details: dict[str, Any] = field(default_factory=dict)  # 영수증·한도 검사 결과


@dataclass(frozen=True)
class HistoryEntry:
    claim_no: str
    action: str  # submit · approve · final_approve · reject · ask_fix · answer_fix
    actor: str
    from_status: str
    to_status: str
    comment: str = ""
    at: datetime = field(default_factory=lambda: datetime.now(UTC))


def submitted(claim: Claim) -> HistoryEntry:
    """청구를 처음 올린 기록."""
    return HistoryEntry(claim.claim_no, "submit", claim.user_id, "", claim.status)


class ConflictError(Exception):
    """버전이 다름: 그사이 다른 사람이 먼저 처리했다."""


class DuplicateReceiptError(Exception):
    """이미 청구한 영수증."""


class ClaimStore(Protocol):
    def add(
        self, claim: Claim
    ) -> Claim: ...  # 번호를 붙이고 제출 이력과 함께 저장. 같은 영수증이면 DuplicateReceiptError

    def get(self, claim_no: str) -> Claim | None: ...

    def find_by_receipt(self, user_id: str, receipt_id: str) -> Claim | None: ...  # 반려는 뺀다

    def list_where(self, *, user_id: str = "", statuses: tuple[str, ...] = ()) -> list[Claim]: ...

    def change_status(
        self, claim_no: str, expected_version: int, status: Status, entry: HistoryEntry
    ) -> Claim: ...  # 상태와 이력을 함께 저장한다. 하나만 남는 일이 없다

    def history(self, claim_no: str) -> list[HistoryEntry]: ...


class MemoryClaimStore:
    """테스트·연습용. 서버를 끄면 청구가 사라진다."""

    def __init__(self) -> None:
        self._claims: dict[str, Claim] = {}
        self._history: list[HistoryEntry] = []

    def add(self, claim: Claim) -> Claim:
        if self.find_by_receipt(claim.user_id, claim.receipt_id) is not None:
            raise DuplicateReceiptError(claim.receipt_id)
        saved = replace(claim, claim_no=f"EX-{len(self._claims) + 1:04d}")
        self._claims[saved.claim_no] = saved
        self._history.append(submitted(saved))
        return saved

    def get(self, claim_no: str) -> Claim | None:
        return self._claims.get(claim_no)

    def find_by_receipt(self, user_id: str, receipt_id: str) -> Claim | None:
        return next(
            (
                c
                for c in self._claims.values()
                if (c.user_id, c.receipt_id) == (user_id, receipt_id) and c.status != "rejected"
            ),
            None,
        )

    def list_where(self, *, user_id: str = "", statuses: tuple[str, ...] = ()) -> list[Claim]:
        return [
            c
            for c in self._claims.values()
            if (not user_id or c.user_id == user_id) and (not statuses or c.status in statuses)
        ]

    def change_status(
        self, claim_no: str, expected_version: int, status: Status, entry: HistoryEntry
    ) -> Claim:
        current = self._claims[claim_no]
        if current.version != expected_version:
            raise ConflictError(claim_no)
        changed = replace(current, status=status, version=current.version + 1)
        self._claims[claim_no] = changed
        self._history.append(entry)  # 추가만 한다: 고치거나 지우는 메서드가 없다
        return changed

    def history(self, claim_no: str) -> list[HistoryEntry]:
        return [h for h in self._history if h.claim_no == claim_no]
