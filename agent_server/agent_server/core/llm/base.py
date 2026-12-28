"""LLM 어댑터의 공통 형식. 코어는 '두뇌가 무엇인지' 모르고 이 형식만 안다."""

from dataclasses import dataclass
from typing import Any, Literal, Protocol


@dataclass(frozen=True)
class ToolInfo:
    """LLM에게 보여 주는 도구 설명 (이름·설명·입력 형식)."""

    name: str
    description: str
    parameters: dict[str, Any]  # JSON Schema


@dataclass(frozen=True)
class ToolCall:
    """LLM의 제안: '이 도구를 이 값으로 실행해 주세요'."""

    name: str
    args: dict[str, Any]
    call_id: str = ""


@dataclass(frozen=True)
class Message:
    role: Literal["user", "assistant", "tool", "system"]
    content: str = ""
    tool_call: ToolCall | None = None  # assistant가 도구를 제안한 경우
    call_id: str = ""  # tool 결과가 어느 제안에 대한 것인지


@dataclass(frozen=True)
class LLMReply:
    text: str = ""  # 사용자에게 할 말 (도구 제안이 없을 때)
    tool_call: ToolCall | None = None


class LLMError(Exception):
    """두뇌에게 묻지 못함 (네트워크·키·응답 형식 문제)."""


class LLM(Protocol):
    def propose(self, history: list[Message], tools: list[ToolInfo]) -> LLMReply: ...
