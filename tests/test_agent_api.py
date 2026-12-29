"""업무도우미 서버 API 시험. 규칙 두뇌·연습용 슬라이스로 조립한 앱에 HTTP로 말을 건다."""

from collections.abc import Callable

import pytest
from agent_server.api import create_app
from agent_server.core.agent.loop import Agent, describe
from agent_server.core.agent.pending import MemoryPendingStore
from agent_server.core.audit import MemoryAuditLog
from agent_server.core.harness.registry import ToolRegistry
from agent_server.core.harness.runner import Harness
from agent_server.core.notify import MemoryNotifier
from agent_server.slices.approval.org import SAMPLE_ORG
from agent_server.slices.demo import tools as demo
from agent_server.slices.demo.brain import RuleLLM
from fastapi.testclient import TestClient


@pytest.fixture
def audit() -> MemoryAuditLog:
    return MemoryAuditLog()


@pytest.fixture
def agent_http(public_key: bytes, audit: MemoryAuditLog) -> TestClient:
    registry = ToolRegistry()
    demo.register(registry, MemoryNotifier())
    agent = Agent(RuleLLM(), Harness(registry, audit), describe(registry), MemoryPendingStore())
    return TestClient(create_app(public_key, agent, SAMPLE_ORG))


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_토큰의_사람으로_대화한다(agent_http: TestClient, token_for: Callable[[str], str]) -> None:
    resp = agent_http.post(
        "/agent/chat", json={"text": "내 정보"}, headers=bearer(token_for("lee"))
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["reply"] == "lee님, 역할은 team_lead이에요."
    assert body["pending"] is None
    assert len(body["request_id"]) == 32


def test_확인_대기와_확인_버튼(
    agent_http: TestClient, token_for: Callable[[str], str], audit: MemoryAuditLog
) -> None:
    kim = bearer(token_for("kim"))
    text = "lee에게 '보고서 올렸습니다' 알려 줘"
    reply = agent_http.post("/agent/chat", json={"text": text}, headers=kim).json()
    pending = reply["pending"]
    assert (pending["tool"], pending["decision"]) == ("send_notice", "need_confirm")
    url = f"/agent/actions/{pending['action_id']}/confirm"
    assert agent_http.post(url, headers=bearer(token_for("lee"))).status_code == 404  # 남의 것
    done = agent_http.post(url, headers=kim)
    assert done.json() == {
        "decision": "executed",
        "reason": "",
        "output": {"to": "lee", "message_id": 1},
        "message": "실행했어요.",
    }
    assert agent_http.post(url, headers=kim).status_code == 404  # 이미 처리함
    assert [r.decision for r in audit.records] == ["need_confirm", "executed"]


def test_거절_버튼(agent_http: TestClient, token_for: Callable[[str], str]) -> None:
    kim = bearer(token_for("kim"))
    reply = agent_http.post("/agent/chat", json={"text": "lee에게 '취소' 알려 줘"}, headers=kim)
    action_id = reply.json()["pending"]["action_id"]
    assert agent_http.post(f"/agent/actions/{action_id}/reject", headers=kim).status_code == 204
    assert agent_http.post(f"/agent/actions/{action_id}/confirm", headers=kim).status_code == 404


def test_토큰이_없거나_빈_말이면_거절(
    agent_http: TestClient, token_for: Callable[[str], str]
) -> None:
    assert agent_http.post("/agent/chat", json={"text": "안녕"}).status_code == 401
    empty = agent_http.post("/agent/chat", json={"text": ""}, headers=bearer(token_for("kim")))
    assert empty.status_code == 422
    assert agent_http.get("/health").json() == {"status": "ok", "service": "agent"}
