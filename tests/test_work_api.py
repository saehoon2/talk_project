"""업무 창구 시험: 영수증 올리기부터 결재·보완까지, 화면이 부르는 HTTP로 끝까지 해 본다."""

from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path

import pytest
from agent_server.api import create_app
from agent_server.brain import WorkRuleLLM
from agent_server.core.agent.loop import Agent, describe
from agent_server.core.agent.memory import TTL_SECONDS, MemoryConversations
from agent_server.core.agent.pending import MemoryPendingStore
from agent_server.core.audit import MemoryAuditLog
from agent_server.core.harness.runner import Harness
from agent_server.core.notify import MemoryNotifier
from agent_server.main import build_registry
from agent_server.slices.approval.advice import advise
from agent_server.slices.approval.store import Claim, MemoryClaimStore
from agent_server.slices.expense.receipt import (
    ReceiptData,
    ReceiptError,
    ReceiptItem,
    SampleReceiptReader,
)
from agent_server.slices.expense.uploads import ReceiptBox
from agent_server.slices.policy_qa.clauses import CLAUSES
from agent_server.slices.policy_qa.search import HashEmbedder, MemoryPolicyIndex
from agent_server.work_api import create_work_router
from fastapi.testclient import TestClient

PNG = b"\x89PNG\r\n\x1a\nfake"
As = Callable[[str], dict[str, str]]


class FakeFiles:
    """올린 파일을 읽는 두뇌 대신. 몇 번 읽었는지 센다."""

    def __init__(self) -> None:
        self.count = 0

    def read_file(self, path: Path) -> ReceiptData:
        self.count += 1
        items = [ReceiptItem(name="정식", amount=180_000)]
        day = date.today() - timedelta(days=1)
        return ReceiptData(date=day, merchant="한식당 가온", items=items, total=180_000)


@pytest.fixture
def files() -> FakeFiles:
    return FakeFiles()


@pytest.fixture
def audit() -> MemoryAuditLog:
    return MemoryAuditLog()


@pytest.fixture
def http(public_key: bytes, tmp_path: Path, files: FakeFiles, audit: MemoryAuditLog) -> TestClient:
    box = ReceiptBox(tmp_path, SampleReceiptReader(), files)
    index = MemoryPolicyIndex(CLAUSES, HashEmbedder())
    registry = build_registry(MemoryNotifier(), MemoryClaimStore(), index, box)
    harness = Harness(registry, audit)
    agent = Agent(
        WorkRuleLLM(),
        harness,
        describe(registry),
        MemoryPendingStore(),
        memory=MemoryConversations(),
    )
    app = create_app(public_key, agent)
    app.include_router(create_work_router(public_key, harness, box))
    return TestClient(app)


@pytest.fixture
def as_user(token_for: Callable[[str], str]) -> As:
    return lambda username: {"Authorization": f"Bearer {token_for(username)}"}


def claim(http: TestClient, headers: dict[str, str], text: str, receipt: str | None = None) -> str:
    """말로 청구하고 제출 버튼까지 누른 뒤 청구 번호를 돌려준다."""
    body = {"text": text, "receipt_id": receipt}
    pending = http.post("/agent/chat", json=body, headers=headers).json()["pending"]
    done = http.post(f"/agent/actions/{pending['action_id']}/confirm", headers=headers).json()
    return str(done["output"]["claim_no"])


def test_올린_영수증으로_청구하면_대조_카드와_확인_카드가_나온다(
    http: TestClient, as_user: As, files: FakeFiles
) -> None:
    kim = as_user("kim")
    receipt = http.post("/agent/receipts", content=PNG, headers=kim).json()["receipt_id"]
    again = http.post("/agent/receipts", content=PNG, headers=kim).json()["receipt_id"]
    assert receipt == again  # 같은 파일은 같은 번호 → 두 번 청구할 수 없다
    body = {"text": "어제 거래처 4명 점심 18만 원 청구해 줘", "receipt_id": receipt}
    reply = http.post("/agent/chat", json=body, headers=kim).json()
    rows = {r["label"]: (r["value"], r["badge"]) for r in reply["cards"][0]["rows"]}
    assert rows["금액"] == ("180,000원", "일치")
    assert rows["1인당"][1] == "규정 충족"
    assert reply["cards"][0]["cites"] == ["경비규정 제12조 1항"]
    shown = {r["label"]: r["value"] for r in reply["pending"]["rows"]}
    assert (shown["참석"], shown["결재"]) == ("4명", "팀장 이서연")
    url = f"/agent/actions/{reply['pending']['action_id']}/confirm"
    assert "제출했어요. 청구 번호 EX-0001" in http.post(url, headers=kim).json()["message"]
    assert files.count == 1  # 판독은 한 번만 하고 결과를 다시 쓴다


def test_남의_영수증은_읽을_수_없다(http: TestClient, as_user: As) -> None:
    receipt = http.post("/agent/receipts", content=PNG, headers=as_user("kim")).json()["receipt_id"]
    body = {"text": "4명 점심 18만 원 청구해 줘", "receipt_id": receipt}
    reply = http.post("/agent/chat", json=body, headers=as_user("lee")).json()
    assert reply["pending"] is None and "찾을 수 없습니다" in reply["reply"]


def test_영수증이_아닌_파일은_받지_않는다(http: TestClient, as_user: As, tmp_path: Path) -> None:
    bad = http.post("/agent/receipts", content=b"MZ-program", headers=as_user("kim"))
    assert (bad.status_code, "JPG, PNG, PDF" in bad.json()["detail"]) == (400, True)
    big = http.post("/agent/receipts", content=PNG + b"0" * 5_300_000, headers=as_user("kim"))
    assert big.status_code == 413
    assert http.post("/agent/receipts", content=PNG).status_code == 401
    with pytest.raises(ReceiptError, match="주인"):
        ReceiptBox(tmp_path, SampleReceiptReader(), None).save("../other", PNG)


def test_사유만_이어서_말해도_앞의_청구를_기억한다(http: TestClient, as_user: As) -> None:
    kim = as_user("kim")
    first = http.post(
        "/agent/chat", json={"text": "부산 호텔 1박 21만 원 r-hotel 청구해 줘"}, headers=kim
    ).json()
    assert first["pending"] is None
    assert [c["title"] for c in first["cards"]] == ["영수증 인식 결과", "규정 점검 결과"]
    second = http.post(
        "/agent/chat", json={"text": "사유는 행사 기간이라 방이 없었어"}, headers=kim
    ).json()
    shown = {r["label"]: r["value"] for r in second["pending"]["rows"]}
    assert shown["사유"] == "행사 기간이라 방이 없었어"
    assert shown["결재"] == "팀장 이서연 → 재무팀 박지호"
    other = http.post(
        "/agent/chat", json={"text": "사유는 행사 기간이라 방이 없었어"}, headers=as_user("lee")
    ).json()
    assert other["pending"] is None  # 다른 사람은 내 대화를 이어받지 못한다


def test_결재함에서_보완을_요청하고_다시_올린다(
    http: TestClient, as_user: As, audit: MemoryAuditLog
) -> None:
    kim, lee = as_user("kim"), as_user("lee")
    no = claim(http, kim, "4명 점심 18만 원 r-1124 청구해 줘")
    [seen] = http.get("/agent/claims/inbox", headers=lee).json()
    assert (seen["user_name"], seen["advice"]) == ("김민준", "승인")
    assert seen["steps"][seen["step"]] == "팀장"
    fix = f"/agent/claims/{no}/fix"
    assert http.post(fix, json={"version": 1}, headers=lee).status_code == 400  # 이유를 적어야 함
    asked = {"version": 1, "comment": "참석자 명단을 적어 주세요"}
    assert "보완 요청" in http.post(fix, json=asked, headers=lee).json()["message"]
    [mine] = http.get("/agent/claims/mine", headers=kim).json()
    assert (mine["status"], mine["fix_request"]) == ("needs_fix", "참석자 명단을 적어 주세요")
    answer = {"version": 2, "comment": "가온상사 3명과 본인"}
    http.post(f"/agent/claims/{no}/answer", json=answer, headers=kim)
    approve = {"version": 3}
    done = http.post(f"/agent/claims/{no}/approve", json=approve, headers=lee).json()
    assert done["output"]["status"] == "approved"
    assert [r.tool for r in audit.records if r.level == 3] == ["ask_fix", "approve_claim"]


def test_직원은_결재함을_못_보고_결재도_못_한다(http: TestClient, as_user: As) -> None:
    kim = as_user("kim")
    no = claim(http, kim, "4명 점심 18만 원 r-1124 청구해 줘")
    assert http.get("/agent/claims/inbox", headers=kim).status_code == 403
    tried = http.post(f"/agent/claims/{no}/approve", json={"version": 1}, headers=kim).json()
    assert tried["decision"] == "denied"


def test_팀장_자신의_청구는_재무팀이_결재한다(http: TestClient, as_user: As) -> None:
    lee = as_user("lee")
    no = claim(http, lee, "4명 점심 18만 원 r-1124 청구해 줘")
    tried = http.post(f"/agent/claims/{no}/approve", json={"version": 1}, headers=lee).json()
    assert "직접 결재할 수 없습니다" in tried["message"]
    done = http.post(f"/agent/claims/{no}/approve", json={"version": 1}, headers=as_user("park"))
    assert done.json()["output"]["status"] == "approved"


def test_규정_목록과_PDF(http: TestClient, as_user: As) -> None:
    kim = as_user("kim")
    assert [p["title"] for p in http.get("/agent/policies", headers=kim).json()][0] == "경비규정"
    pdf = http.get("/agent/policies/출장규정.pdf", headers=kim)
    assert pdf.content.startswith(b"%PDF")
    assert http.get("/agent/policies/없는규정.pdf", headers=kim).status_code == 404


def details(**changed: object) -> dict[str, object]:
    base = {"limit": 200_000, "over_by": 0, "basis": "1인 50,000원 × 4명", "people": 4, "days": 1}
    base |= {"cite": "경비규정 제12조 1항", "exception_cite": "", "merchant": "가온"}  # type: ignore[dict-item]
    return {**base, "receipt_date": "2026-12-01", **changed}


def test_검토_의견은_규칙으로_정하고_근거를_붙인다() -> None:
    def make(no: str, **changed: object) -> Claim:
        return Claim(
            no, "kim", "영업팀", "meal", 180_000, no, False, "", details=details(**changed)
        )

    ok = make("EX-0001")
    assert advise(ok, [ok]).verdict == "승인"
    twin = advise(ok, [ok, make("EX-0002")])
    assert (twin.verdict, "EX-0002" in twin.reasons[-1]) == ("확인 필요", True)
    late = advise(make("EX-0003", days=31), [])
    assert (late.verdict, late.cites[-1]) == ("반려", "경비규정 제22조")
    assert advise(Claim("EX-0004", "kim", "영업팀", "meal", 1, "r", False, ""), []).cites == []


def test_대화_기억은_시간이_지나면_잊는다() -> None:
    now = [0.0]
    memory = MemoryConversations(clock=lambda: now[0])
    memory.remember("kim", "안녕", "네")
    assert [m.content for m in memory.recall("kim")] == ["안녕", "네"]
    assert memory.recall("lee") == []
    now[0] = TTL_SECONDS + 1.0
    assert memory.recall("kim") == []
