"""연습용 슬라이스의 도구 4개. 하네스의 등급별 경로(L0 실행·L1 초안·L2 확인 대기)를 보려고 만든다.

4권에서 진짜 업무 슬라이스(규정 질문·경비·결재)가 같은 방식으로 도구를 등록한다.
"""

from datetime import date
from typing import Any

from pydantic import BaseModel, Field
from shared.claims import Role

from agent_server.core.harness.context import CallContext
from agent_server.core.harness.levels import Level
from agent_server.core.harness.registry import ToolRegistry, ToolSpec
from agent_server.core.notify import Notifier

WEEKDAYS = "월화수목금토일"
EVERYONE: frozenset[Role] = frozenset({"employee", "team_lead", "finance", "admin"})


class NoInput(BaseModel):
    pass


class NoticeInput(BaseModel):
    to: str = Field(pattern=r"^[a-z0-9_]{3,30}$", description="받는 사람 아이디 (예: lee)")
    text: str = Field(min_length=1, max_length=500, description="보낼 내용")


def today(_args: NoInput, _ctx: CallContext) -> dict[str, Any]:
    now = date.today()
    return {"date": now.isoformat(), "weekday": WEEKDAYS[now.weekday()]}


def my_info(_args: NoInput, ctx: CallContext) -> dict[str, Any]:
    return {"user_id": ctx.user_id, "role": ctx.role}  # 토큰에서 온 정보만 쓴다


def draft_notice(args: NoticeInput, ctx: CallContext) -> dict[str, Any]:
    return {"to": args.to, "text": f"[{ctx.user_id}님의 전달] {args.text}"}  # 보내지는 않는다


def register(registry: ToolRegistry, notifier: Notifier) -> None:
    def send_notice(args: NoticeInput, ctx: CallContext) -> dict[str, Any]:
        message_id = notifier.notify(args.to, f"[{ctx.user_id}님의 전달] {args.text}")
        return {"to": args.to, "message_id": message_id}

    tools = [
        ToolSpec("today", Level.L0, EVERYONE, NoInput, today, "오늘 날짜와 요일"),
        ToolSpec("my_info", Level.L0, EVERYONE, NoInput, my_info, "로그인한 사람의 아이디·역할"),
        ToolSpec("draft_notice", Level.L1, EVERYONE, NoticeInput, draft_notice, "알림 초안"),
        ToolSpec("send_notice", Level.L2, EVERYONE, NoticeInput, send_notice, "동료에게 알림 전송"),
    ]
    for spec in tools:
        registry.register(spec)
