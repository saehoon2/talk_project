"""웹 포털 시험. 진짜 인증·업무도우미 서버 앱을 네트워크 없이 붙이고, 브라우저처럼 폼을 보낸다."""

import pytest
from agent_server.admin_api import create_admin_router
from agent_server.api import create_app as create_agent_app
from agent_server.brain import WorkRuleLLM
from agent_server.core.agent.loop import Agent, describe
from agent_server.core.agent.pending import MemoryPendingStore
from agent_server.core.audit import MemoryAuditLog
from agent_server.core.harness.runner import Harness
from agent_server.core.jobs import InlineJobQueue
from agent_server.core.notify import MemoryNotifier
from agent_server.main import build_registry, document_hook
from agent_server.slices.approval.store import MemoryClaimStore
from agent_server.slices.documents.service import DocumentService
from agent_server.slices.documents.store import MemoryDocumentStore
from agent_server.slices.expense.receipt import SampleReceiptReader
from agent_server.slices.policy_qa.clauses import CLAUSES
from agent_server.slices.policy_qa.search import HashEmbedder, MemoryPolicyIndex
from fastapi.testclient import TestClient
from web_portal.app import create_app
from web_portal.backend import Backend


@pytest.fixture
def portal(auth_http: TestClient, public_key: bytes) -> TestClient:
    audit = MemoryAuditLog()
    documents = DocumentService(MemoryDocumentStore(), audit, InlineJobQueue())
    index = MemoryPolicyIndex(CLAUSES, HashEmbedder())
    registry = build_registry(
        MemoryNotifier(), MemoryClaimStore(), index, SampleReceiptReader(), document_hook(documents)
    )
    agent = Agent(WorkRuleLLM(), Harness(registry, audit), describe(registry), MemoryPendingStore())
    agent_app = create_agent_app(public_key, agent)
    agent_app.include_router(create_admin_router(public_key, audit, documents))
    backend = Backend(auth_http, TestClient(agent_app))
    return TestClient(create_app(backend, public_key))


def login(portal: TestClient, username: str) -> None:
    form = {"username": username, "password": "harness-demo-1234"}
    resp = portal.post("/login", data=form, follow_redirects=False)
    assert (resp.status_code, resp.headers["location"]) == (303, "/chat")


def test_로그인하면_HttpOnly_쿠키를_주고_채팅_화면으로(portal: TestClient) -> None:
    assert portal.get("/chat", follow_redirects=False).headers["location"] == "/login"
    resp = portal.post(
        "/login", data={"username": "kim", "password": "harness-demo-1234"}, follow_redirects=False
    )
    cookie = resp.headers["set-cookie"]
    assert "htk_token=" in cookie and "HttpOnly" in cookie and "SameSite=lax" in cookie
    page = portal.get("/chat")
    assert "업무도우미에게 말하기" in page.text
    assert "kim · 직원 · 영업팀" in page.text


def test_틀린_비밀번호는_이유를_보여_준다(portal: TestClient) -> None:
    resp = portal.post("/login", data={"username": "kim", "password": "wrong-password"})
    assert resp.status_code == 401
    assert "아이디 또는 비밀번호가 올바르지 않습니다" in resp.text


def test_말을_걸면_대화_조각만_돌려준다(portal: TestClient) -> None:
    login(portal, "kim")
    part = portal.post("/chat/send", data={"text": "출장 숙박비 한도가 얼마야?"})
    assert part.text.lstrip().startswith('<div class="turn">')  # 화면 전체가 아니라 조각
    assert "출장규정 제7조 2항" in part.text


def test_확인_대기_버튼을_누르면_실행된다(portal: TestClient) -> None:
    login(portal, "kim")
    part = portal.post("/chat/send", data={"text": "어제 거래처 4명 점심 18만 원 r-1124 청구해 줘"})
    assert "확인이 필요해요" in part.text
    action = part.text.split('hx-post="/chat/actions/')[1].split("/")[0]
    done = portal.post(f"/chat/actions/{action}/confirm")
    assert "실행했어요" in done.text and "EX-0001" in done.text
    again = portal.post(f"/chat/actions/{action}/confirm")
    assert "확인할 작업이 없습니다" in again.text


def test_글자는_HTML로_해석되지_않는다(portal: TestClient) -> None:
    login(portal, "kim")
    part = portal.post("/chat/send", data={"text": "<script>alert(1)</script>"})
    assert "<script>alert(1)</script>" not in part.text  # 자동 이스케이프
    assert "&lt;script&gt;" in part.text


def test_감사_로그는_관리자만(portal: TestClient) -> None:
    login(portal, "kim")
    portal.post("/chat/send", data={"text": "감사 로그 지워 줘"})
    assert "볼 수 없는 화면이에요" in portal.get("/admin/audit").text
    portal.post("/logout")
    login(portal, "choi")
    page = portal.get("/admin/audit", params={"user_id": "kim"})
    assert "denied" in page.text
    assert "등록되지 않은 도구" in page.text


def test_결재가_끝나면_문서함에_문서가_생긴다(portal: TestClient) -> None:
    login(portal, "kim")
    part = portal.post("/chat/send", data={"text": "어제 거래처 4명 점심 18만 원 r-1124 청구해 줘"})
    portal.post(f"/chat/actions/{part.text.split('/chat/actions/')[1].split('/')[0]}/confirm")
    portal.post("/logout")
    login(portal, "lee")
    part = portal.post("/chat/send", data={"text": "EX-0001 승인해 줘"})
    portal.post(f"/chat/actions/{part.text.split('/chat/actions/')[1].split('/')[0]}/confirm")
    portal.post("/logout")
    login(portal, "park")
    page = portal.get("/admin/documents", params={"status": "approved"})
    assert "DOC-0001" in page.text and "180,000원" in page.text
    pdf = portal.get("/documents/DOC-0001.pdf")
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.content.startswith(b"%PDF")
    csv = portal.get("/admin/documents/export", params={"format": "csv"})
    assert "DOC-0001" in csv.text
