from collections.abc import Callable

from agent_server.api import create_app
from agent_server.core.agent.loop import Agent
from agent_server.core.agent.pending import MemoryPendingStore
from agent_server.core.audit import MemoryAuditLog
from agent_server.core.harness.registry import ToolRegistry
from agent_server.core.harness.runner import Harness
from agent_server.core.llm.scripted import ScriptedLLM
from agent_server.slices.approval.org import SAMPLE_ORG
from fastapi.testclient import TestClient


def empty_agent() -> Agent:
    harness = Harness(ToolRegistry(), MemoryAuditLog())
    return Agent(ScriptedLLM([]), harness, [], MemoryPendingStore())


def test_업무도우미_서버_health(public_key: bytes) -> None:
    resp = TestClient(create_app(public_key, empty_agent(), SAMPLE_ORG)).get("/health")
    assert resp.json() == {"status": "ok", "service": "agent"}


def test_업무도우미_서버도_인증_서버의_토큰을_알아본다(
    public_key: bytes, token_for: Callable[[str], str]
) -> None:
    http = TestClient(create_app(public_key, empty_agent(), SAMPLE_ORG))
    headers = {"Authorization": f"Bearer {token_for('park')}"}
    assert http.post("/agent/chat", json={"text": "안녕"}, headers=headers).status_code == 200
    assert http.post("/agent/chat", json={"text": "안녕"}).status_code == 401
