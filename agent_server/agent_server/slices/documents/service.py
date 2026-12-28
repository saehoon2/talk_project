"""결재 문서화(v1.1): 결재가 끝나면 문서를 만들어 저장하고, 문서 지문을 감사 로그에 남긴다.

PDF 만들기는 시간이 걸리므로 작업 큐로 넘기고, 결재 요청은 기다리지 않고 바로 끝난다.
"""

import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from agent_server.core.audit import AuditLog, AuditRecord
from agent_server.core.jobs import JobQueue
from agent_server.policies.categories import CATEGORIES
from agent_server.slices.documents.bundle import bundle_pdf, to_csv
from agent_server.slices.documents.render import STATUS_NAMES, render_document
from agent_server.slices.documents.store import (
    DecidedClaim,
    Document,
    DocumentStore,
    ExportRecord,
    Filters,
    Scan,
)

FindScan = Callable[[DecidedClaim], Scan | None]
EXPORT_ROLES = {"finance", "admin"}  # 일괄 출력은 재무·관리자만
VIEW_ROLES = {"finance", "admin"}  # 문서 한 장은 본인·같은 부서 팀장·재무·관리자


class DocumentAccessError(Exception):
    """이 사람은 이 문서(또는 일괄 출력)를 볼 수 없음."""


@dataclass(frozen=True)
class ExportFile:
    content: bytes
    media_type: str
    filename: str


def doc_no_for(claim_no: str) -> str:
    return "DOC-" + claim_no.removeprefix("EX-")  # 청구 하나에 문서 하나: EX-0001 → DOC-0001


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class DocumentService:
    def __init__(
        self,
        store: DocumentStore,
        audit: AuditLog,
        queue: JobQueue,
        find_scan: FindScan = lambda _claim: None,
    ) -> None:
        self._find_scan = find_scan  # 영수증 원본을 찾아 주는 함수 (조립 지점이 잇는다)
        self._store = store
        self._audit = audit
        self._queue = queue

    def claim_decided(self, claim: DecidedClaim) -> None:
        """결재 슬라이스가 '결재가 끝났다'고 알려 주는 곳(조립 지점이 잇는다). 일은 큐로 넘긴다."""
        self._queue.submit(lambda: self.make(claim))

    def without_document(self, claim_nos: list[str]) -> list[str]:
        """결재는 끝났는데 문서가 없는 청구. 문서를 만들기 전에 서버가 꺼지면 생긴다."""
        made = self._store.doc_nos()
        return [n for n in claim_nos if doc_no_for(n) not in made]

    def make(self, claim: DecidedClaim) -> Document:
        doc_no = doc_no_for(claim.claim_no)
        existing = self._store.get(doc_no)
        if existing is not None:  # 같은 알림이 두 번 와도 문서는 하나 (멱등)
            return existing
        pdf = render_document(doc_no, claim, self._find_scan(claim))
        document = Document(doc_no, claim, sha256(pdf), pdf)
        self._store.add(document)
        self._record(
            "make_document", doc_no, {"claim_no": claim.claim_no, "sha256": document.sha256}
        )
        return document

    def get(self, doc_no: str, user_id: str, role: str, dept: str) -> Document | None:
        document = self._store.get(doc_no)
        if document is None:
            return None
        c = document.claim
        allowed = (
            c.user_id == user_id or role in VIEW_ROLES or (role == "team_lead" and c.dept == dept)
        )
        if not allowed:
            raise DocumentAccessError(doc_no)
        return document

    def search(self, filters: Filters, role: str) -> list[Document]:
        if role not in EXPORT_ROLES:
            raise DocumentAccessError("결재 문서함은 재무·관리자만 볼 수 있습니다")
        return self._store.search(filters)

    def export(self, filters: Filters, fmt: str, actor: str, role: str) -> ExportFile:
        docs = self.search(filters, role)
        now = datetime.now(UTC)
        if fmt == "csv":
            data = to_csv(docs).encode()
            file = ExportFile(data, "text/csv; charset=utf-8", "documents.csv")
        else:
            data = bundle_pdf(docs, _describe(filters), now, self._find_scan)
            file = ExportFile(data, "application/pdf", "documents.pdf")
        doc_nos = [d.doc_no for d in docs]
        digest = sha256(data)
        self._store.add_export(
            ExportRecord(actor, role, _plain(filters), doc_nos, fmt, digest, now)
        )
        self._record(
            "export_documents", ",".join(doc_nos), {"fmt": fmt, "sha256": digest}, actor, role
        )
        return file

    def _record(
        self,
        tool: str,
        target: str,
        args: dict[str, str],
        actor: str = "system",
        role: str = "system",
    ) -> None:
        self._audit.write(
            AuditRecord(
                f"doc-{target}"[:64],
                actor,
                role,
                tool,
                0,
                "executed",
                "",
                {"target": target, **args},
            )
        )


def _plain(filters: Filters) -> dict[str, str]:
    return {k: str(v) for k, v in vars(filters).items() if v not in (None, "")}


def _describe(filters: Filters) -> str:
    names = {
        "date_from": "시작",
        "date_to": "끝",
        "dept": "부서",
        "category": "항목",
        "status": "결과",
    }
    words = {**{c.key: c.name for c in CATEGORIES.values()}, **STATUS_NAMES}
    return ", ".join(f"{names[k]} {words.get(v, v)}" for k, v in _plain(filters).items()) or "전체"
