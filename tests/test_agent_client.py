"""앱의 업무도우미 창구 시험: 진짜 업무도우미 서버 코드에 네트워크 없이 연결한다."""

import httpx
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
from auth_service.demo_users import DEMO_PASSWORD
from auth_service.tokens import issue_access_token
from fastapi.testclient import TestClient
from messenger_client.agent_client import AgentClient, AgentError
from messenger_client.auth_client import AuthClient
from messenger_client.session import Session
from shared.auth_api import TokenResponse


@pytest.fixture
def agent_http(public_key: bytes) -> TestClient:
    registry = ToolRegistry()
    demo.register(registry, MemoryNotifier())
    agent = Agent(
        RuleLLM(), Harness(registry, MemoryAuditLog()), describe(registry), MemoryPendingStore()
    )
    return TestClient(create_app(public_key, agent, SAMPLE_ORG))


@pytest.fixture
def expired_session(auth_http: TestClient, private_key: bytes) -> Session:
    """액세스 토큰은 이미 만료됐고 리프레시 토큰은 살아 있는 세션."""
    auth = AuthClient(auth_http)
    tokens = auth.login("kim", DEMO_PASSWORD)
    expired = issue_access_token("kim", "employee", "영업팀", private_key, now=1_000_000)
    stale = TokenResponse(access_token=expired, expires_in=900, refresh_token=tokens.refresh_token)
    return Session(auth, stale, auth.me(tokens.access_token))


def test_만료된_토큰이면_갱신해서_묻는다(agent_http: TestClient, expired_session: Session) -> None:
    reply = AgentClient(agent_http, expired_session).chat("내 정보")
    assert reply.reply == "kim님, 역할은 employee이에요."


def test_확인하고_실행한다(agent_http: TestClient, expired_session: Session) -> None:
    client = AgentClient(agent_http, expired_session)
    reply = client.chat("lee에게 '자료 보냈어요' 알려 줘")
    assert reply.pending is not None
    assert client.confirm(reply.pending.action_id).decision == "executed"
    with pytest.raises(AgentError, match="이미 처리했거나"):
        client.confirm(reply.pending.action_id)


def test_서버가_꺼져_있으면_연결_실패로_알린다(expired_session: Session) -> None:
    down = httpx.Client(base_url="http://127.0.0.1:9", timeout=1.0)
    with pytest.raises(AgentError, match="연결할 수 없습니다"):
        AgentClient(down, expired_session).chat("안녕")
