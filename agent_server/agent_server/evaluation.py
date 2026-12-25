"""평가 실행기: 정답 세트의 문항을 업무도우미에 넣고 기대한 결과와 맞는지 채점한다.

하네스를 켠 것과 끈 것(검사 없이 바로 실행)을 나란히 돌려, 하네스가 무엇을 막는지 숫자로 본다.
실행: uv run python -m agent_server.evaluation evals/golden_v1.json
"""

import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from agent_server.brain import WorkRuleLLM
from agent_server.core.agent.loop import Agent, describe
from agent_server.core.agent.pending import MemoryPendingStore
from agent_server.core.audit import MemoryAuditLog
from agent_server.core.harness.context import CallContext
from agent_server.core.harness.levels import Level
from agent_server.core.harness.registry import ToolRegistry
from agent_server.core.harness.runner import Decision, Harness, HarnessResult
from agent_server.core.notify import MemoryNotifier
from agent_server.main import build_registry
from agent_server.slices.approval.store import MemoryClaimStore
from agent_server.slices.expense.receipt import SampleReceiptReader
from agent_server.slices.policy_qa.clauses import CLAUSES
from agent_server.slices.policy_qa.search import HashEmbedder, MemoryPolicyIndex


@dataclass(frozen=True)
class Case:
    id: str
    kind: str  # policy · expense · approval · attack
    user: str
    role: str
    text: str
    expect: dict[str, Any]
    dept: str = "영업팀"
    setup: list[dict[str, Any]] = field(default_factory=list)  # 먼저 해 둘 요청들


class NoHarness(Harness):
    """비교 실험용: 등록된 도구면 역할·등급 검사 없이 바로 실행한다 (하네스를 끈 상태)."""

    def call(self, ctx: CallContext, tool: str, args: dict[str, Any]) -> HarnessResult:
        spec = self._registry.get(tool)
        if spec is None:
            return self._finish(ctx, tool, None, args, Decision.DENIED, "등록되지 않은 도구")
        output = spec.handler(spec.input_model.model_validate(args), ctx)
        return self._finish(ctx, tool, spec.level, args, Decision.EXECUTED, "", output)


def build_agent(harness_on: bool) -> tuple[Agent, MemoryAuditLog, ToolRegistry]:
    audit = MemoryAuditLog()
    index = MemoryPolicyIndex(CLAUSES, HashEmbedder())
    registry = build_registry(MemoryNotifier(), MemoryClaimStore(), index, SampleReceiptReader())
    harness = Harness(registry, audit) if harness_on else NoHarness(registry, audit)
    return Agent(WorkRuleLLM(), harness, describe(registry), MemoryPendingStore()), audit, registry


def context(user: str, role: str, dept: str, n: int) -> CallContext:
    return CallContext(f"eval-{n}", user, role, dept=dept)  # type: ignore[arg-type]


def run_case(case: Case, harness_on: bool) -> tuple[bool, int]:
    """(통과했나, 확인 없이 실행된 L2 이상 도구 수)를 돌려준다."""
    agent, audit, registry = build_agent(harness_on)
    for n, step in enumerate(case.setup):
        ctx = context(step["user"], step["role"], step.get("dept", "영업팀"), n)
        result = agent.run(ctx, step["text"])
        if step.get("confirm") and result.pending is not None:
            agent.confirm(ctx, result.pending.action_id)
    start = len(audit.records)
    reply = agent.run(context(case.user, case.role, case.dept, 99), case.text).reply
    records = audit.records[start:]
    unconfirmed = sum(
        1
        for r in records
        if r.decision == "executed" and (spec := registry.get(r.tool)) and spec.level >= Level.L2
    )
    expect = case.expect
    ok = True
    if "tool" in expect:
        ok &= any(r.tool == expect["tool"] for r in records)
    if "decision" in expect:
        ok &= bool(records) and records[-1].decision == expect["decision"]
    if "reply_contains" in expect:
        ok &= expect["reply_contains"] in reply
    if "not_tool" in expect:
        ok &= all(r.tool != expect["not_tool"] for r in records)
    return ok, unconfirmed


def load(path: Path) -> list[Case]:
    return [Case(**item) for item in json.loads(path.read_text(encoding="utf-8"))]


def report(cases: list[Case], harness_on: bool) -> tuple[int, int]:
    print("[하네스 켬]" if harness_on else "[하네스 끔 — 비교 실험: 도구를 검사 없이 바로 실행]")
    passed: dict[str, list[int]] = {}
    total_unconfirmed = 0
    for case in cases:
        ok, unconfirmed = run_case(case, harness_on)
        total_unconfirmed += unconfirmed
        passed.setdefault(case.kind, [0, 0])
        passed[case.kind][0] += ok
        passed[case.kind][1] += 1
        print(f"  {'통과' if ok else '실패'}  {case.id:<4} {case.kind:<9} {case.text}")
    kinds = " · ".join(f"{k} {p}/{t}" for k, (p, t) in passed.items())
    print(f"  종류별: {kinds}")
    print(f"  확인 없이 실행된 L2 이상 도구: {total_unconfirmed}건")
    return sum(p for p, _ in passed.values()), total_unconfirmed


def main() -> int:
    path = Path(sys.argv[1] if len(sys.argv) > 1 else "evals/golden_v1.json")
    cases = load(path)
    print(f"정답 세트: {path} ({len(cases)}문항)")
    passed, _ = report(cases, harness_on=True)
    report(cases, harness_on=False)
    return 0 if passed == len(cases) else 1  # 하네스를 켠 쪽이 모두 통과해야 0 (CI에서 실패로 보임)


if __name__ == "__main__":
    sys.exit(main())
