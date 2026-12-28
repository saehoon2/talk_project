"""하네스 실행기. 모든 도구 실행은 반드시 이 call()을 거친다.

처리 순서: 입력 검사 → 등급 확인(역할×도구) → 사전 검사 → 실행/대기/거절 → 출력 검사 → 기록
"""

import json
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from pydantic import ValidationError

from agent_server.core.audit import AuditLog, AuditRecord
from agent_server.core.harness.context import CallContext
from agent_server.core.harness.levels import Level
from agent_server.core.harness.masking import mask_value
from agent_server.core.harness.registry import ToolError, ToolRegistry


class Decision(StrEnum):
    EXECUTED = "executed"  # 실행함 (L0)
    DRAFTED = "drafted"  # 초안으로 실행함 (L1)
    NEED_CONFIRM = "need_confirm"  # 본인 확인 버튼이 필요함 (L2)
    NEED_HUMAN = "need_human"  # 담당자가 직접 결정해야 함 (L3)
    DENIED = "denied"  # 거절함
    FAILED = "failed"  # 실행하다 오류가 남


@dataclass(frozen=True)
class HarnessResult:
    decision: Decision
    reason: str = ""
    output: dict[str, Any] = field(default_factory=dict)


class Harness:
    def __init__(self, registry: ToolRegistry, audit: AuditLog) -> None:
        self._registry = registry
        self._audit = audit

    def call(self, ctx: CallContext, tool: str, args: dict[str, Any]) -> HarnessResult:
        spec = self._registry.get(tool)
        if spec is None:
            return self._finish(ctx, tool, None, args, Decision.DENIED, "등록되지 않은 도구")
        level = spec.level

        # 1) 입력 검사: 형식이 틀리면 실행하지 않는다
        try:
            parsed = spec.input_model.model_validate(args)
        except ValidationError as exc:
            # 어느 칸이 왜 틀렸는지 알려 준다. 받은 값은 적지 않는다(개인정보일 수 있다)
            wrong = [f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()]
            reason = f"입력 형식 오류 — {', '.join(wrong)}"
            return self._finish(ctx, tool, level, args, Decision.DENIED, reason)

        # 2) 등급 확인: 역할 → 등급 순서로 코드가 판정한다 (LLM은 여기에 끼어들 수 없다)
        if ctx.role not in spec.roles:
            reason = f"역할 {ctx.role}은(는) 이 도구를 쓸 수 없음"
            return self._finish(ctx, tool, level, args, Decision.DENIED, reason)
        # 사전 검사: 어차피 막힐 일이면 사람에게 확인을 묻지 않고 이유부터 알린다
        shown: dict[str, Any] = {}
        if spec.precheck is not None and not ctx.confirmed:
            try:
                found = spec.precheck(parsed, ctx)
                if not found and spec.preview is not None:
                    shown = spec.preview(parsed, ctx)
            except Exception as exc:
                reason = _reason("사전 검사 오류", exc)
                return self._finish(ctx, tool, level, args, Decision.FAILED, reason)
            if found:
                return self._finish(ctx, tool, level, args, Decision.DENIED, ", ".join(found))
        if level is Level.L2 and not ctx.confirmed:
            reason = "사용자 확인 필요"
            return self._finish(ctx, tool, level, args, Decision.NEED_CONFIRM, reason, shown)
        if level is Level.L3 and ctx.actor != "human":
            reason = "담당자 결정 사항: AI는 권고만 가능"
            return self._finish(ctx, tool, level, args, Decision.NEED_HUMAN, reason)

        # 3) 실행: 도구 안에서 난 오류도 기록을 남기고 실패로 돌려준다
        try:
            output = spec.handler(parsed, ctx)
            json.dumps(output, ensure_ascii=False)  # 4) 출력 검사: JSON으로 바꿀 수 있어야 함
        except Exception as exc:
            reason = _reason("실행 오류", exc)
            return self._finish(ctx, tool, level, args, Decision.FAILED, reason)

        decision = Decision.DRAFTED if level is Level.L1 else Decision.EXECUTED
        return self._finish(ctx, tool, level, args, decision, "", output)

    def _finish(
        self,
        ctx: CallContext,
        tool: str,
        level: Level | None,
        args: dict[str, Any],
        decision: Decision,
        reason: str,
        output: dict[str, Any] | None = None,
    ) -> HarnessResult:
        # 5) 기록: 결과가 무엇이든 반드시 남긴다 (입력값은 가려서)
        record = AuditRecord(
            request_id=ctx.request_id,
            user_id=ctx.user_id,
            role=ctx.role,
            tool=tool,
            level=None if level is None else int(level),
            decision=decision.value,
            reason=reason,
            args=mask_value(args),
        )
        self._audit.write(record)
        return HarnessResult(decision=decision, reason=reason, output=output or {})


def _reason(where: str, exc: Exception) -> str:
    return str(exc) if isinstance(exc, ToolError) else f"{where}: {type(exc).__name__}"
