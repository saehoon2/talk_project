"""직원 정보 시험: 업무도우미 서버가 인증 서버의 직원 정보로 결재할 사람을 정한다."""

from collections.abc import Callable
from pathlib import Path

import httpx
import pytest
from agent_server.api import create_app as create_agent_app
from agent_server.brain import WorkRuleLLM
from agent_server.core.agent.loop import Agent, describe
from agent_server.core.agent.pending import MemoryPendingStore
from agent_server.core.audit import MemoryAuditLog
from agent_server.core.harness.runner import Harness
from agent_server.core.notify import MemoryNotifier
from agent_server.main import build_registry
from agent_server.people_http import KEEP_SECONDS, RETRY_SECONDS, HttpPeople
from agent_server.slices.approval.org import SAMPLE_PEOPLE, Org, PeopleError
from agent_server.slices.approval.store import MemoryClaimStore
from agent_server.slices.expense.receipt import SampleReceiptReader
from agent_server.slices.expense.uploads import ReceiptBox
from agent_server.slices.policy_qa.search import HashEmbedder, MemoryPolicyIndex
from agent_server.work_api import create_work_router
from auth_service.api import create_app
from auth_service.service import AuthService
from fastapi.testclient import TestClient

KEY = "test-service-key"


class Clock:
    now = 0.0

    def __call__(self) -> float:
        return self.now


class Server:
    """켜고 끌 수 있는 가짜 인증 서버."""

    def __init__(self) -> None:
        self.on, self.asked = True, 0

    def __call__(self, _request: httpx.Request) -> httpx.Response:
        self.asked += 1
        if not self.on:
            raise httpx.ConnectError("꺼짐")
        return httpx.Response(200, json=[p.model_dump() for p in SAMPLE_PEOPLE])

    def people(self, clock: Clock) -> HttpPeople:
        http = httpx.Client(base_url="http://auth", transport=httpx.MockTransport(self))
        return HttpPeople(http, KEY, clock)


def test_인증_서버의_직원_정보를_열쇠로_가져온다(service: AuthService, public_key: bytes) -> None:
    auth = TestClient(create_app(service, public_key, KEY))
    found = HttpPeople(auth, KEY).all()
    # 시험용 직원이 인증 서버의 연습용 계정과 어긋나지 않는지도 본다
    assert found == sorted(SAMPLE_PEOPLE, key=lambda p: p.username)
    assert "password_hash" not in auth.get("/staff", headers={"X-Service-Key": KEY}).text
    with pytest.raises(PeopleError):
        HttpPeople(auth, "guess").all()


@pytest.mark.parametrize("server_key", ["", KEY])
def test_열쇠가_없으면_직원_정보를_주지_않는다(
    service: AuthService, public_key: bytes, server_key: str
) -> None:
    auth = TestClient(create_app(service, public_key, server_key))
    assert auth.get("/staff").status_code == 401
    assert auth.get("/staff", headers={"X-Service-Key": ""}).status_code == 401


def test_잠깐_들고_있다가_다시_묻고_꺼지면_마지막_것을_쓴다() -> None:
    server, clock = Server(), Clock()
    people = server.people(clock)
    assert people.all() == people.all() == SAMPLE_PEOPLE
    assert server.asked == 1
    server.on, clock.now = False, KEEP_SECONDS
    assert people.all() == SAMPLE_PEOPLE
    assert server.asked == 2


def test_한_번도_못_받았으면_이유를_알리고_켜지면_이어_간다() -> None:
    server, clock = Server(), Clock()
    server.on = False
    people = server.people(clock)
    for _ in range(3):  # 요청마다 꺼진 서버를 기다리지 않는다
        with pytest.raises(PeopleError):
            people.all()
    assert server.asked == 1
    server.on, clock.now = True, RETRY_SECONDS
    assert Org(people).name("kim") == "김민준"


def test_직원_정보가_없으면_500_대신_503으로_알린다(
    public_key: bytes, token_for: Callable[[str], str], tmp_path: Path
) -> None:
    server = Server()
    server.on = False
    org = Org(server.people(Clock()))
    box = ReceiptBox(tmp_path, SampleReceiptReader(), None)
    index = MemoryPolicyIndex([], HashEmbedder())
    registry = build_registry(MemoryNotifier(), MemoryClaimStore(), index, box, org)
    harness = Harness(registry, MemoryAuditLog())
    agent = Agent(WorkRuleLLM(), harness, describe(registry), MemoryPendingStore())
    app = create_agent_app(public_key, agent, org)
    app.include_router(create_work_router(public_key, harness, box, org))
    http, kim = TestClient(app), {"Authorization": f"Bearer {token_for('kim')}"}
    body = {"text": "4명 점심 18만 원 r-1124 청구해 줘"}
    reply = http.post("/agent/chat", json=body, headers=kim)
    assert reply.status_code == 503 and "직원 정보" in reply.json()["detail"]
    park = {"Authorization": f"Bearer {token_for('park')}"}
    assert http.get("/agent/claims/inbox", headers=kim).status_code == 403
    assert http.get("/agent/claims/inbox", headers=park).status_code == 200
