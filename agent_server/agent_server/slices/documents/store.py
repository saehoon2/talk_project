"""결재 문서와 일괄 출력 기록의 저장소. 둘 다 추가만 한다(고치기·지우기 없음)."""

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta, timezone
from typing import Any, Protocol

KST = timezone(timedelta(hours=9))  # 기간 검색은 한국 날짜로 (DB에는 UTC로 저장)


@dataclass(frozen=True)
class HistoryLine:
    at: datetime
    action: str
    actor: str
    from_status: str
    to_status: str
    comment: str


@dataclass(frozen=True)
class DecidedClaim:
    """결재가 끝난 청구. 결재 슬라이스의 Claim을 모르는 이 슬라이스만의 형식(조립 지점이 바꿈)."""

    claim_no: str
    user_id: str
    dept: str
    category: str
    amount: int
    reason: str
    exception: bool
    status: str  # approved · rejected
    decided_at: datetime
    history: tuple[HistoryLine, ...]
    receipt_id: str = ""
    details: dict[str, Any] = field(default_factory=dict)  # 영수증·한도 검사 결과
    people: dict[str, str] = field(default_factory=dict)  # 아이디 → 결재할 때의 이름

    def name(self, user_id: str) -> str:
        return self.people.get(user_id, user_id)


@dataclass(frozen=True)
class Scan:
    """올린 영수증 원본."""

    content: bytes
    media_type: str


@dataclass(frozen=True)
class Document:
    doc_no: str
    claim: DecidedClaim
    sha256: str  # PDF 바이트의 SHA-256. 내용이 한 글자라도 바뀌면 달라진다
    pdf: bytes


@dataclass(frozen=True)
class ExportRecord:
    actor: str
    role: str
    filters: dict[str, Any]
    doc_nos: list[str]
    fmt: str  # pdf · csv
    sha256: str
    at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass(frozen=True)
class Filters:
    date_from: date | None = None
    date_to: date | None = None
    dept: str = ""
    category: str = ""
    status: str = ""

    def match(self, claim: DecidedClaim) -> bool:
        day = claim.decided_at.astimezone(KST).date()
        return (
            (self.date_from is None or day >= self.date_from)
            and (self.date_to is None or day <= self.date_to)
            and (not self.dept or claim.dept == self.dept)
            and (not self.category or claim.category == self.category)
            and (not self.status or claim.status == self.status)
        )


class DocumentStore(Protocol):
    def add(self, document: Document) -> None: ...

    def get(self, doc_no: str) -> Document | None: ...

    def doc_nos(self) -> set[str]: ...

    def search(self, filters: Filters) -> list[Document]: ...

    def add_export(self, record: ExportRecord) -> None: ...


class MemoryDocumentStore:
    def __init__(self) -> None:
        self._docs: dict[str, Document] = {}
        self.exports: list[ExportRecord] = []

    def add(self, document: Document) -> None:
        self._docs.setdefault(document.doc_no, document)  # 같은 번호는 처음 것을 그대로 둔다

    def get(self, doc_no: str) -> Document | None:
        return self._docs.get(doc_no)

    def doc_nos(self) -> set[str]:
        return set(self._docs)

    def search(self, filters: Filters) -> list[Document]:
        found = [d for d in self._docs.values() if filters.match(d.claim)]
        return sorted(found, key=lambda d: d.doc_no)

    def add_export(self, record: ExportRecord) -> None:
        self.exports.append(record)
