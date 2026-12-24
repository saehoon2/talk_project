from typing import Any

import pytest
from agent_server.core.harness.context import CallContext
from agent_server.core.harness.levels import Level
from agent_server.core.harness.registry import ToolRegistry, ToolSpec
from pydantic import BaseModel


class Empty(BaseModel):
    pass


def noop(_args: Empty, _ctx: CallContext) -> dict[str, Any]:
    return {}


def test_금지_등급은_등록할_수_없다() -> None:
    spec = ToolSpec("delete_audit_log", Level.L4, frozenset({"admin"}), Empty, noop)
    with pytest.raises(ValueError, match="L4"):
        ToolRegistry().register(spec)


def test_같은_이름은_두_번_등록할_수_없다() -> None:
    registry = ToolRegistry()
    spec = ToolSpec("today", Level.L0, frozenset({"employee"}), Empty, noop)
    registry.register(spec)
    with pytest.raises(ValueError, match="이미 등록"):
        registry.register(spec)


def test_역할이_없는_도구는_등록할_수_없다() -> None:
    with pytest.raises(ValueError, match="역할"):
        ToolRegistry().register(ToolSpec("orphan", Level.L0, frozenset(), Empty, noop))


def test_등록한_도구는_이름순으로_꺼낸다() -> None:
    registry = ToolRegistry()
    for name in ["send_notice", "today"]:
        registry.register(ToolSpec(name, Level.L0, frozenset({"employee"}), Empty, noop))
    assert [spec.name for spec in registry.all()] == ["send_notice", "today"]
    assert registry.get("today") is not None
    assert registry.get("unknown") is None
    assert Level.L3 > Level.L2  # 등급은 숫자처럼 크기를 비교할 수 있다
