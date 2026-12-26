"""결재 문서 저장소. 추가만 한다(고치기·지우기 없음)."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Protocol

KST = timezone(timedelta(hours=9))  # 문서에는 한국 시각으로 적는다 (DB에는 UTC로 저장)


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


@dataclass(frozen=True)
class Document:
    doc_no: str
    claim: DecidedClaim
    sha256: str  # PDF 바이트의 SHA-256. 내용이 한 글자라도 바뀌면 달라진다
    pdf: bytes


class DocumentStore(Protocol):
    def add(self, document: Document) -> None: ...

    def get(self, doc_no: str) -> Document | None: ...


class MemoryDocumentStore:
    def __init__(self) -> None:
        self._docs: dict[str, Document] = {}

    def add(self, document: Document) -> None:
        self._docs.setdefault(document.doc_no, document)  # 같은 번호는 처음 것을 그대로 둔다

    def get(self, doc_no: str) -> Document | None:
        return self._docs.get(doc_no)
