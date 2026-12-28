"""도구 등록부. 슬라이스는 여기에 도구를 등록하고, AI는 등록된 도구만 쓸 수 있다."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel
from shared.claims import Role

from agent_server.core.harness.context import CallContext
from agent_server.core.harness.levels import Level

Precheck = Callable[[Any, CallContext], list[str]]  # 확인을 묻기 전에 찾은 문제 (없으면 빈 목록)
Handler = Callable[[Any, CallContext], dict[str, Any]]  # (검사한 입력, 요청 정보) → 결과


class ToolError(Exception):
    """사용자에게 그대로 알려도 되는 실패 이유. 다른 예외는 종류 이름만 남긴다."""


@dataclass(frozen=True)
class ToolSpec:
    name: str  # 도구 이름 (예: send_notice)
    level: Level  # 권한 등급
    roles: frozenset[Role]  # 이 도구를 쓸 수 있는 역할
    input_model: type[BaseModel]  # 입력 형식 (Pydantic)
    handler: Handler  # 실제로 일을 하는 함수
    description: str = ""  # LLM에게 보여 줄 설명
    precheck: Precheck | None = None  # 문제가 있으면 확인 버튼을 띄우지 않고 거절한다
    preview: Handler | None = None  # 확인 화면에 함께 보여 줄 값 (실행은 하지 않는다)
    for_llm: bool = True  # False면 화면 버튼으로만 쓰는 도구. LLM에게 알려 주지 않는다


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        if spec.level is Level.L4:
            raise ValueError(f"금지 등급(L4) 도구는 등록할 수 없습니다: {spec.name}")
        if spec.name in self._tools:
            raise ValueError(f"이미 등록된 도구입니다: {spec.name}")
        if not spec.roles:
            raise ValueError(f"사용할 수 있는 역할이 없습니다: {spec.name}")
        self._tools[spec.name] = spec

    def get(self, name: str) -> ToolSpec | None:
        return self._tools.get(name)

    def all(self) -> list[ToolSpec]:
        return [self._tools[name] for name in sorted(self._tools)]
