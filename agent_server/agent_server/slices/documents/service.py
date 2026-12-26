"""결재 문서화(v1.1): 결재가 끝나면 문서를 만들어 저장하고, 문서 지문을 감사 로그에 남긴다.

PDF 만들기는 시간이 걸리므로 작업 큐로 넘기고, 결재 요청은 기다리지 않고 바로 끝난다.
"""

import hashlib

from agent_server.core.audit import AuditLog, AuditRecord
from agent_server.core.jobs import JobQueue
from agent_server.slices.documents.render import render_document
from agent_server.slices.documents.store import DecidedClaim, Document, DocumentStore

VIEW_ROLES = {"finance", "admin"}  # 문서 한 장은 본인·같은 부서 팀장·재무·관리자


class DocumentAccessError(Exception):
    """이 사람은 이 문서를 볼 수 없음."""


def doc_no_for(claim_no: str) -> str:
    return "DOC-" + claim_no.removeprefix("EX-")  # 청구 하나에 문서 하나: EX-0001 → DOC-0001


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class DocumentService:
    def __init__(self, store: DocumentStore, audit: AuditLog, queue: JobQueue) -> None:
        self._store = store
        self._audit = audit
        self._queue = queue

    def claim_decided(self, claim: DecidedClaim) -> None:
        """결재 슬라이스가 '결재가 끝났다'고 알려 주는 곳(조립 지점이 잇는다). 일은 큐로 넘긴다."""
        self._queue.submit(lambda: self.make(claim))

    def make(self, claim: DecidedClaim) -> Document:
        doc_no = doc_no_for(claim.claim_no)
        existing = self._store.get(doc_no)
        if existing is not None:  # 같은 알림이 두 번 와도 문서는 하나 (멱등)
            return existing
        pdf = render_document(doc_no, claim)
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
