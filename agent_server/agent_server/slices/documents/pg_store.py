"""PostgreSQL에 결재 문서를 저장한다. MemoryDocumentStore와 같은 약속을 지킨다."""

from datetime import datetime
from typing import Any

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from agent_server.slices.documents.store import DecidedClaim, Document, HistoryLine


def _claim_json(claim: DecidedClaim) -> dict[str, Any]:
    data = {k: v for k, v in vars(claim).items() if k != "history"}
    data["decided_at"] = claim.decided_at.isoformat()  # JSON에는 시각을 글자로 넣는다
    data["history"] = [{**vars(h), "at": h.at.isoformat()} for h in claim.history]
    return data


def _claim_from(data: dict[str, Any]) -> DecidedClaim:
    history = tuple(
        HistoryLine(**{**h, "at": datetime.fromisoformat(h["at"])}) for h in data["history"]
    )
    fields = {**data, "decided_at": datetime.fromisoformat(data["decided_at"]), "history": history}
    return DecidedClaim(**fields)


class PostgresDocumentStore:
    def __init__(self, dsn: str) -> None:
        self._dsn = dsn

    def add(self, document: Document) -> None:
        c = document.claim
        with psycopg.connect(self._dsn) as conn:
            conn.execute(  # 같은 문서 번호가 이미 있으면 아무것도 하지 않는다 (멱등)
                "INSERT INTO approval_documents (doc_no, claim_no, claim, dept, category, status,"
                " decided_at, sha256, pdf) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)"
                " ON CONFLICT (doc_no) DO NOTHING",
                (
                    document.doc_no,
                    c.claim_no,
                    Jsonb(_claim_json(c)),
                    c.dept,
                    c.category,
                    c.status,
                    c.decided_at,
                    document.sha256,
                    document.pdf,
                ),
            )

    def get(self, doc_no: str) -> Document | None:
        with psycopg.connect(self._dsn, row_factory=dict_row) as conn:
            row = conn.execute(
                "SELECT doc_no, claim, sha256, pdf FROM approval_documents WHERE doc_no = %s",
                (doc_no,),
            ).fetchone()
        return None if row is None else _document(row)


def _document(row: dict[str, Any]) -> Document:
    return Document(row["doc_no"], _claim_from(row["claim"]), row["sha256"], bytes(row["pdf"]))
