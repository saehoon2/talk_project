"""업무도우미 API에서 앱과 업무도우미 서버가 주고받는 형식 — 둘 사이의 계약."""

from typing import Any

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class PendingOut(BaseModel):
    """확인을 기다리는 행동. 앱은 action_id만 들고 있다가 버튼을 누르면 보낸다."""

    action_id: str
    tool: str
    args: dict[str, Any]
    decision: str  # need_confirm(본인 확인) 또는 need_human(담당자 결정)


class ChatReply(BaseModel):
    reply: str
    pending: PendingOut | None = None
    request_id: str  # 감사 로그·추적에서 이 요청을 찾는 번호


class ActionResult(BaseModel):
    decision: str  # executed · drafted · denied · failed …
    reason: str = ""
    output: dict[str, Any] = Field(default_factory=dict)
