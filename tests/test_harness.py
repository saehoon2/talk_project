"""하네스 실행기 시험. 등급별 연습용 도구 다섯 개로 판정과 기록을 확인한다."""

from typing import Any, Literal

import pytest
from agent_server.core.audit import MemoryAuditLog
from agent_server.core.harness.context import CallContext
from agent_server.core.harness.levels import Level
from agent_server.core.harness.registry import ToolRegistry, ToolSpec
from agent_server.core.harness.runner import Decision, Harness
from pydantic import BaseModel, Field
from shared.claims import Role

STAFF: frozenset[Role] = frozenset({"employee", "team_lead"})


class Memo(BaseModel):
    text: str = Field(min_length=1, max_length=50)


def echo(args: Memo, ctx: CallContext) -> dict[str, Any]:
    return {"text": args.text, "by": ctx.user_id}


def broken(args: Memo, ctx: CallContext) -> dict[str, Any]:
    raise RuntimeError("도구 안의 버그")


@pytest.fixture
def audit() -> MemoryAuditLog:
    return MemoryAuditLog()


@pytest.fixture
def harness(audit: MemoryAuditLog) -> Harness:
    registry = ToolRegistry()
    registry.register(ToolSpec("read_memo", Level.L0, STAFF, Memo, echo))
    registry.register(ToolSpec("draft_memo", Level.L1, STAFF, Memo, echo))
    registry.register(ToolSpec("send_memo", Level.L2, STAFF, Memo, echo))
    registry.register(ToolSpec("approve_memo", Level.L3, frozenset({"team_lead"}), Memo, echo))
    registry.register(ToolSpec("broken", Level.L0, STAFF, Memo, broken))
    return Harness(registry, audit)


def ctx(
    role: Role = "employee", actor: Literal["ai", "human"] = "ai", confirmed: bool = False
) -> CallContext:
    return CallContext("req-1", "kim", role, actor, confirmed)


@pytest.mark.parametrize(
    ("tool", "decision"),
    [
        ("read_memo", Decision.EXECUTED),  # L0: 바로 실행
        ("draft_memo", Decision.DRAFTED),  # L1: 초안으로 실행
        ("send_memo", Decision.NEED_CONFIRM),  # L2: 확인 전에는 실행하지 않음
        ("delete_audit_log", Decision.DENIED),  # 등록되지 않은 도구
    ],
)
def test_등급마다_판정이_다르다(harness: Harness, tool: str, decision: Decision) -> None:
    assert harness.call(ctx(), tool, {"text": "회의 3시"}).decision is decision


def test_확인_버튼을_누르면_L2를_실행한다(harness: Harness) -> None:
    result = harness.call(ctx(confirmed=True), "send_memo", {"text": "회의 3시"})
    assert result.decision is Decision.EXECUTED
    assert result.output == {"text": "회의 3시", "by": "kim"}


def test_L3는_AI가_아니라_사람만_실행한다(harness: Harness) -> None:
    lead_ai = harness.call(ctx("team_lead"), "approve_memo", {"text": "승인"})
    lead_human = harness.call(ctx("team_lead", "human"), "approve_memo", {"text": "승인"})
    assert lead_ai.decision is Decision.NEED_HUMAN
    assert lead_human.decision is Decision.EXECUTED


def test_역할이_없으면_사람이_눌러도_거절(harness: Harness) -> None:
    result = harness.call(ctx("employee", "human", True), "approve_memo", {"text": "승인"})
    assert result.decision is Decision.DENIED
    assert "employee" in result.reason


def test_입력_형식이_틀리면_실행하지_않는다(harness: Harness) -> None:
    result = harness.call(ctx(), "read_memo", {"text": ""})
    assert result.decision is Decision.DENIED
    assert result.reason.startswith("입력 형식 오류 — text: ")  # 어느 칸이 틀렸는지 알려 준다


def test_도구가_실패해도_서버는_멈추지_않고_기록한다(
    harness: Harness, audit: MemoryAuditLog
) -> None:
    result = harness.call(ctx(), "broken", {"text": "x"})
    assert (result.decision, result.reason) == (Decision.FAILED, "실행 오류: RuntimeError")
    assert audit.records[-1].decision == "failed"


def test_모든_호출은_가려진_채로_감사_로그에_남는다(
    harness: Harness, audit: MemoryAuditLog
) -> None:
    harness.call(ctx(), "read_memo", {"text": "010-1234-5678로 연락"})
    harness.call(ctx(), "delete_audit_log", {})
    first, second = audit.records
    assert (first.tool, first.level, first.decision) == ("read_memo", 0, "executed")
    assert first.args == {"text": "[전화번호]로 연락"}  # 기록에도 개인정보는 가려서
    assert (second.level, second.decision) == (None, "denied")
