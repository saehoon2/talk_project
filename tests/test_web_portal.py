"""웹 포털 시험. 진짜 인증·업무도우미 서버 앱을 네트워크 없이 붙이고, 브라우저처럼 폼을 보낸다."""

import io
from datetime import date, timedelta
from pathlib import Path

import httpx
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
from agent_server.slices.approval.org import SAMPLE_ORG
from agent_server.slices.approval.store import MemoryClaimStore
from agent_server.slices.documents.service import DocumentService
from agent_server.slices.documents.store import MemoryDocumentStore
from agent_server.slices.expense.receipt import ReceiptData, ReceiptItem, SampleReceiptReader
from agent_server.slices.expense.uploads import ReceiptBox
from agent_server.slices.policy_qa.clauses import CLAUSES
from agent_server.slices.policy_qa.search import HashEmbedder, MemoryPolicyIndex
from agent_server.work_api import create_work_router
from fastapi.testclient import TestClient
from PIL import Image
from shared.auth_api import TokenResponse
from web_portal.app import create_app
from web_portal.backend import Backend, BackendError
from web_portal.renewal import Renewer


def small_png() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (40, 60), "white").save(out, "PNG")
    return out.getvalue()


PNG = small_png()


class FakeFiles:
    def read_file(self, path: Path) -> ReceiptData:
        items = [ReceiptItem(name="정식", amount=180_000)]
        day = date.today() - timedelta(days=1)
        return ReceiptData(date=day, merchant="한식당 가온", items=items, total=180_000)


@pytest.fixture
def portal(auth_http: TestClient, public_key: bytes, tmp_path: Path) -> TestClient:
    audit = MemoryAuditLog()
    documents = DocumentService(MemoryDocumentStore(), audit, InlineJobQueue())
    index = MemoryPolicyIndex(CLAUSES, HashEmbedder())
    box = ReceiptBox(tmp_path, SampleReceiptReader(), FakeFiles())
    registry = build_registry(
        MemoryNotifier(),
        MemoryClaimStore(),
        index,
        box,
        SAMPLE_ORG,
        document_hook(documents, SAMPLE_ORG),
    )
    harness = Harness(registry, audit)
    agent = Agent(WorkRuleLLM(), harness, describe(registry), MemoryPendingStore())
    agent_app = create_agent_app(public_key, agent, SAMPLE_ORG)
    agent_app.include_router(create_admin_router(public_key, audit, documents))
    agent_app.include_router(create_work_router(public_key, harness, box, SAMPLE_ORG))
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
    assert "영업팀 김민준 · 직원" in page.text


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
    assert "규정 안의 건이에요" in part.text and "팀장 이서연" in part.text
    action = part.text.split('hx-post="/chat/actions/')[1].split("/")[0]
    done = portal.post(f"/chat/actions/{action}/confirm")
    assert "제출했어요. 청구 번호 EX-0001" in done.text
    again = portal.post(f"/chat/actions/{action}/confirm")
    assert "이미 처리했거나" in again.text


def test_글자는_HTML로_해석되지_않는다(portal: TestClient) -> None:
    login(portal, "kim")
    part = portal.post("/chat/send", data={"text": "<script>alert(1)</script>"})
    assert "<script>alert(1)</script>" not in part.text  # 자동 이스케이프
    assert "&lt;script&gt;" in part.text


def test_감사_로그는_관리자만(portal: TestClient) -> None:
    login(portal, "kim")
    portal.post("/chat/send", data={"text": "감사 로그 지워 줘"})
    for path in ("/admin/audit", "/admin/documents"):
        blocked = portal.get(path)
        assert blocked.status_code == 403 and "볼 수 없는 화면이에요" in blocked.text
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
    assert page.text.count("접대비(식대)") == 2  # 고르는 칸과 표: 이름은 서버에서 받는다
    pdf = portal.get("/documents/DOC-0001.pdf")
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.content.startswith(b"%PDF")
    csv = portal.get("/admin/documents/export", params={"format": "csv"})
    assert "DOC-0001" in csv.text


def test_영수증을_올려_청구하고_결재함에서_승인한다(portal: TestClient) -> None:
    login(portal, "kim")
    blocked = portal.get("/inbox")
    assert blocked.status_code == 403 and "볼 수 없는 화면이에요" in blocked.text
    file = {"receipt": ("점심.png", PNG, "image/png")}
    form = {"text": "어제 거래처 4명 점심 18만 원 청구해 줘"}
    part = portal.post("/chat/send", data=form, files=file).text
    assert "영수증 인식 결과" in part and "규정 충족" in part and "점심.png" in part
    portal.post(f"/chat/actions/{part.split('/chat/actions/')[1].split('/')[0]}/confirm")
    assert "EX-0001" in portal.get("/claims").text
    portal.post("/logout")
    login(portal, "lee")
    page = portal.get("/inbox").text
    assert "검토 의견: 승인" in page and "한식당 가온" in page
    assert "/claims/EX-0001/receipt" in page
    assert portal.get("/claims/EX-0001/receipt").content == PNG
    empty = portal.post("/claims/EX-0001/reject", data={"version": "1"})
    assert "사유를 적어 주세요" in empty.text
    done = portal.post("/claims/EX-0001/approve", data={"version": "1"})
    assert "승인 완료" in done.text and "결재를 기다리는 청구가 없어요" in done.text
    portal.post("/logout")
    login(portal, "kim")
    assert "/documents/DOC-0001.pdf" in portal.get("/claims").text  # 본인도 결재 문서를 연다
    assert portal.get("/documents/DOC-0001.pdf").content.startswith(b"%PDF")


def test_규정_문서를_웹에서_연다(portal: TestClient) -> None:
    login(portal, "kim")
    assert "출장규정" in portal.get("/policies").text
    assert portal.get("/policies/출장규정.pdf").content.startswith(b"%PDF")


def test_업무도우미가_꺼져_있으면_오류_대신_이유를_보여_준다(
    auth_http: TestClient, public_key: bytes
) -> None:
    down = httpx.Client(base_url="http://127.0.0.1:1", timeout=1.0)
    portal = TestClient(create_app(Backend(auth_http, down), public_key))
    login(portal, "lee")
    for path in ("/inbox", "/claims", "/policies"):
        page = portal.get(path)
        assert page.status_code == 503 and "서버에 연결할 수 없습니다" in page.text
    assert portal.get("/chat").status_code == 200  # 대화 화면은 그대로 열린다


def test_토큰이_끝나도_쓰던_화면이_이어지고_로그아웃하면_끝난다(portal: TestClient) -> None:
    login(portal, "kim")
    first = portal.cookies["htk_refresh"]
    portal.cookies.delete("htk_token")  # 15분이 지나 브라우저가 지운 상황
    page = portal.get("/claims", follow_redirects=False)
    assert page.status_code == 200
    made = page.headers.get_list("set-cookie")
    assert [c.split("=")[0] for c in made] == ["htk_token", "htk_refresh"]
    assert all("HttpOnly" in c for c in made)
    latest = portal.cookies["htk_refresh"]
    assert latest != first  # 한 번 쓴 리프레시 토큰은 버린다

    portal.post("/logout")
    assert "htk_refresh" not in portal.cookies
    portal.cookies.set("htk_refresh", latest)  # 훔쳐 둔 쿠키로도 되살릴 수 없다
    assert portal.get("/claims", follow_redirects=False).headers["location"] == "/login"


def test_연장은_동시에_와도_한_번만_하고_실패하면_포기한다() -> None:
    now, asked = [0.0], []

    def refresh(token: str) -> TokenResponse:
        asked.append(token)
        if token == "bad":
            raise BackendError("다시 로그인해 주세요", 401)
        return TokenResponse(access_token="new", expires_in=900, refresh_token="next")

    renewer = Renewer(refresh, clock=lambda: now[0])
    assert renewer.renew("old") == renewer.renew("old")
    assert asked == ["old"]
    now[0] = 31.0
    renewer.renew("old")
    assert asked == ["old", "old"]
    assert renewer.renew("bad") is None


def test_관리자도_결재함을_본다(portal: TestClient) -> None:
    login(portal, "choi")
    page = portal.get("/inbox")
    assert page.status_code == 200 and "결재함" in page.text
    login(portal, "kim")
    assert "결재함</a>" not in portal.get("/chat").text


def test_화면에_필요한_파일을_밖에서_받지_않는다(portal: TestClient) -> None:
    page = portal.get("/login").text
    assert 'src="/static/htmx-2.0.4.min.js"' in page
    assert "https://" not in page  # 인터넷이 막힌 사내망에서도 화면이 동작해야 한다
    assert "htmx" in portal.get("/static/htmx-2.0.4.min.js").text
