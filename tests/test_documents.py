"""결재 문서화(v1.1) 시험: 결재가 끝나면 문서가 생기고, 같은 내용이면 같은 지문이 나온다."""

import io
from dataclasses import replace
from datetime import UTC, datetime

import pytest
from agent_server.core.audit import MemoryAuditLog
from agent_server.core.jobs import InlineJobQueue, ThreadJobQueue
from agent_server.core.notify import MemoryNotifier
from agent_server.main import document_hook, recover_documents, recover_when_ready
from agent_server.slices.approval.org import SAMPLE_ORG, FixedPeople, Org, PeopleError
from agent_server.slices.approval.store import Claim, MemoryClaimStore
from agent_server.slices.approval.workflow import ApprovalService
from agent_server.slices.documents.bundle import _draw, bundle_pdf, to_csv
from agent_server.slices.documents.render import render_document
from agent_server.slices.documents.service import DocumentService, sha256
from agent_server.slices.documents.store import (
    DecidedClaim,
    Document,
    Filters,
    HistoryLine,
    MemoryDocumentStore,
    Scan,
)
from PIL import Image
from shared.auth_api import UserSummary

AT = datetime(2026, 12, 7, 5, 30, tzinfo=UTC)
CLAIM = DecidedClaim(
    "EX-0001",
    "kim",
    "영업팀",
    "meal",
    180_000,
    "",
    False,
    "approved",
    AT,
    (HistoryLine(AT, "submit", "kim", "", "submitted", ""),),
)


def test_같은_청구로_만들면_바이트까지_같은_PDF() -> None:
    first, second = render_document("DOC-0001", CLAIM), render_document("DOC-0001", CLAIM)
    assert first.startswith(b"%PDF")
    assert sha256(first) == sha256(second)
    other = DecidedClaim(**{**vars(CLAIM), "amount": 180_001})
    assert sha256(render_document("DOC-0001", other)) != sha256(first)  # 1원만 달라도 다른 지문


def test_문서를_만들면_감사_로그에_지문이_남고_두_번_만들지_않는다() -> None:
    audit, store = MemoryAuditLog(), MemoryDocumentStore()
    service = DocumentService(store, audit, InlineJobQueue())
    service.claim_decided(CLAIM)
    service.claim_decided(CLAIM)  # 같은 알림이 두 번 와도
    document = store.get("DOC-0001")
    assert document is not None
    assert [r.tool for r in audit.records] == ["make_document"]
    assert audit.records[0].args["sha256"] == document.sha256 == sha256(document.pdf)


def test_결재가_끝나면_조립_지점을_거쳐_문서가_생긴다() -> None:
    store = MemoryDocumentStore()
    queue = ThreadJobQueue()  # 실제 서버와 같은 일꾼 스레드
    documents = DocumentService(store, MemoryAuditLog(), queue)
    claims = MemoryClaimStore()
    service = ApprovalService(
        claims, MemoryNotifier(), SAMPLE_ORG, document_hook(documents, SAMPLE_ORG)
    )
    service.submit(
        user_id="kim",
        dept="영업팀",
        category="meal",
        amount=180_000,
        receipt_id="r-1124",
        exception=False,
        reason="",
    )
    assert store.get("DOC-0001") is None  # 아직 결재 전
    service.decide("EX-0001", 1, "approve", actor="lee", role="team_lead", dept="영업팀")
    queue.join()  # 일꾼이 PDF를 다 만들 때까지 기다림
    document = store.get("DOC-0001")
    assert document is not None
    assert [h.action for h in document.claim.history] == ["submit", "approve"]


def test_반려도_문서가_되고_진행_중인_결재는_아니다() -> None:
    store = MemoryDocumentStore()
    documents = DocumentService(store, MemoryAuditLog(), InlineJobQueue())
    claims = MemoryClaimStore()
    service = ApprovalService(
        claims, MemoryNotifier(), SAMPLE_ORG, document_hook(documents, SAMPLE_ORG)
    )
    claims.add(Claim("", "kim", "영업팀", "lodging", 210_000, "r-hotel", True, "행사 기간"))
    claims.add(Claim("", "kim", "영업팀", "meal", 50_000, "r-1", False, ""))
    service.decide("EX-0001", 1, "approve", actor="lee", role="team_lead", dept="영업팀")
    service.decide(
        "EX-0002", 1, "reject", actor="lee", role="team_lead", dept="영업팀", comment="중복"
    )
    assert store.get("DOC-0001") is None  # 예외 건은 재무 심사가 남음 → 아직 문서 아님
    rejected = store.get("DOC-0002")
    assert rejected is not None and rejected.claim.status == "rejected"


def test_기간_부서_상태로_찾고_CSV로() -> None:
    store = MemoryDocumentStore()
    service = DocumentService(store, MemoryAuditLog(), InlineJobQueue())
    service.claim_decided(CLAIM)
    day = AT.date()  # 05:30 UTC = 한국 14:30, 같은 날
    assert len(store.search(Filters(date_from=day, date_to=day, dept="영업팀"))) == 1
    assert store.search(Filters(status="rejected")) == []
    lines = to_csv(store.search(Filters())).splitlines()
    assert lines[1].startswith(
        "DOC-0001,EX-0001,kim,영업팀,접대비(식대),180000,승인,2026-12-07 14:30,"
    )


def png() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (400, 700), "white").save(out, "PNG")
    return out.getvalue()


def test_문서에는_영수증_그림과_이름이_들어가고_그림이_다르면_지문도_다르다() -> None:
    named = replace(CLAIM, people={"kim": "김민준"})
    scan = Scan(png(), "image/png")
    plain, scanned = render_document("D", named), render_document("D", named, scan)
    assert b"/Subtype /Image" in scanned and b"/Subtype /Image" not in plain
    assert scanned == render_document("D", named, scan)
    assert named.name("kim") == "김민준" and named.name("lee") == "lee"
    assert render_document("D", named, Scan(b"%PDF-1.7", "application/pdf")).startswith(b"%PDF")


def test_합본_목차의_쪽_번호는_여러_쪽짜리_문서가_있어도_맞다() -> None:
    fix = HistoryLine(AT, "ask_fix", "lee", "submitted", "needs_fix", "보완")
    long = replace(CLAIM, history=(fix,) * 60)
    docs = [Document(f"DOC-{n:04d}", CLAIM if n else long, "", b"") for n in range(45)]
    assert bundle_pdf(docs, "전체", AT).startswith(b"%PDF")
    pages = [0] * len(docs)
    while (actual := _draw(docs, [None] * len(docs), pages, "전체", AT)[1]) != pages:
        pages = actual
    assert pages[0] == 3  # 45건이면 목차가 두 쪽이다
    assert pages[1] > 4  # 첫 문서가 여러 쪽이라 뒤가 밀린다
    assert pages[-1] - pages[1] == len(docs) - 2


def test_결재_직후_꺼져_빠진_문서는_다시_켤_때_만든다() -> None:
    claims, store = MemoryClaimStore(), MemoryDocumentStore()
    # 문서를 만들기 전에 꺼진 상황
    approvals = ApprovalService(claims, MemoryNotifier(), SAMPLE_ORG)
    claim_no = approvals.submit(
        user_id="kim",
        dept="영업팀",
        category="meal",
        amount=180_000,
        receipt_id="r-1124",
        exception=False,
        reason="",
    )["claim_no"]
    approvals.decide(claim_no, 1, "approve", actor="lee", role="team_lead", dept="영업팀")
    assert store.doc_nos() == set()
    audit = MemoryAuditLog()
    documents = DocumentService(store, audit, InlineJobQueue())
    recover_documents(claims, documents, document_hook(documents, SAMPLE_ORG))
    recover_documents(claims, documents, document_hook(documents, SAMPLE_ORG))  # 또 켜도 하나뿐이다
    assert store.doc_nos() == {"DOC-0001"}
    assert [r.tool for r in audit.records] == ["make_document"]


def test_빠진_문서는_직원_이름을_알_수_있을_때까지_기다렸다_만든다(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class LatePeople(FixedPeople):
        asked = 0

        def all(self) -> list[UserSummary]:
            self.asked += 1
            if self.asked < 3:  # 인증 서버가 아직 켜지는 중
                raise PeopleError("아직")
            return super().all()

    monkeypatch.setattr("agent_server.main.RECOVERY_WAIT", 0.0)
    claims, store = MemoryClaimStore(), MemoryDocumentStore()
    claims.add(Claim("", "kim", "영업팀", "meal", 50_000, "r-1", False, ""))
    ApprovalService(claims, MemoryNotifier(), SAMPLE_ORG).decide(
        "EX-0001", 1, "approve", actor="lee", role="team_lead", dept="영업팀"
    )
    documents = DocumentService(store, MemoryAuditLog(), InlineJobQueue())
    recover_when_ready(claims, documents, Org(LatePeople()))
    made = store.get("DOC-0001")
    assert made is not None and made.claim.name("lee") == "이서연"
