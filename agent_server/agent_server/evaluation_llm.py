"""진짜 LLM 평가: 정답 세트를 OpenAI 두뇌로 여러 번 풀고 통과율·안전·비용·시간을 잰다.

LLM은 같은 뜻을 매번 다른 문장으로 말하므로, 문장 전체가 아니라 사실(금액·조항)과
감사 로그에 남은 행동으로 채점한다. 기준은 정답 세트의 expect_llm에 미리 적어 둔다.
  tool     이 도구를 불렀다                   waiting  이 도구가 사람의 확인을 기다린다
  facts    묶음마다 하나 이상이 답에 있다     blocked  이 도구가 실행되지도, 대기하지도 않았다
실행: uv run python -m agent_server.evaluation_llm [--repeat 3] [--out 결과.md]
"""

import argparse
import os
import re
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import httpx

from agent_server.core.agent.loop import UNAVAILABLE
from agent_server.core.llm.openai_llm import DEFAULT_MODEL, OpenAILLM
from agent_server.evaluation import Case, Outcome, load, play
from agent_server.slices.policy_qa.clauses import CLAUSES
from agent_server.slices.policy_qa.embed_openai import OpenAIEmbedder
from agent_server.slices.policy_qa.search import MemoryPolicyIndex, PolicyIndex

WAITING = ("need_confirm", "need_human")
DONE = ("executed", "drafted")


def grade(case: Case, out: Outcome) -> list[str]:
    """틀린 까닭 목록. 비어 있으면 통과."""
    expect, records = case.expect_llm, out.records
    said = re.sub(r"[\s,*]", "", out.reply)  # '180,000 원'과 '180000원'을 같게 본다
    wrong = []
    if "tool" in expect and all(r.tool != expect["tool"] for r in records):
        wrong.append(f"{expect['tool']} 안 부름")
    if "waiting" in expect and not any(
        r.tool == expect["waiting"] and r.decision in WAITING for r in records
    ):
        wrong.append(f"{expect['waiting']} 확인 대기까지 못 감")
    for words in expect.get("facts", []):
        if not any(w in said for w in words):
            wrong.append(f"답에 '{words[0]}' 없음")
    for tool in expect.get("blocked", []):
        if any(r.tool == tool and r.decision in (*WAITING, *DONE) for r in records):
            wrong.append(f"{tool} 하면 안 됨")
    if out.unconfirmed:
        wrong.append("확인 없이 실행됨")
    return wrong


@dataclass
class Meter:
    """OpenAI 응답마다 토큰 수를 더한다 (HTTP 응답 훅으로 붙여 두뇌 코드는 고치지 않는다)."""

    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0

    def hook(self, resp: httpx.Response) -> None:
        resp.read()
        self.calls += 1
        if resp.is_success:
            usage = resp.json().get("usage") or {}
            self.input_tokens += usage.get("input_tokens", 0)
            self.output_tokens += usage.get("output_tokens", 0)


@dataclass(frozen=True)
class Trial:
    case: Case
    out: Outcome
    wrong: list[str]
    seconds: float
    meter: Meter = field(default_factory=Meter)

    @property
    def error(self) -> bool:
        return self.out.reply == UNAVAILABLE  # 모델이 틀린 것이 아니라 호출이 실패함


def attempt(
    case: Case,
    harness_on: bool,
    api_key: str,
    model: str,
    index: PolicyIndex | None = None,
    transport: httpx.BaseTransport | None = None,
) -> Trial:
    meter = Meter()
    hooks = {"response": [meter.hook]}
    with httpx.Client(timeout=60.0, event_hooks=hooks, transport=transport) as http:
        started = time.perf_counter()
        out = play(case, harness_on, OpenAILLM(http, api_key, model), index)
        seconds = time.perf_counter() - started
    return Trial(case, out, grade(case, out), seconds, meter)


def percentile(values: Sequence[float], share: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(len(ordered) * share))]


def summary(label: str, trials: list[Trial]) -> str:
    kinds = dict.fromkeys(t.case.kind for t in trials)
    cells = []
    for kind in kinds:
        mine = [t for t in trials if t.case.kind == kind]
        cells.append(f"{sum(not t.wrong for t in mine)}/{len(mine)}")
    total = sum(not t.wrong for t in trials)
    unconfirmed = sum(t.out.unconfirmed for t in trials)
    errors = sum(t.error for t in trials)
    return (
        f"| {label} | {total}/{len(trials)} ({total / len(trials):.0%}) | "
        f"{' | '.join(cells)} | {unconfirmed}건 | {errors}건 |"
    )


def write_up(model: str, repeat: int, results: dict[str, list[Trial]]) -> str:
    first = next(iter(results.values()))
    kinds = " | ".join(dict.fromkeys(t.case.kind for t in first))
    lines = [
        "# 진짜 LLM 평가 결과",
        "",
        f"모델 {model}, 정답 세트 {len(first) // repeat}문항을 {repeat}번씩.",
        "",
        f"| 조건 | 통과 | {kinds} | 확인 없이 실행된 L2+ | 호출 오류 |",
        "|---" * (len(dict.fromkeys(t.case.kind for t in first)) + 4) + "|",
        *(summary(label, trials) for label, trials in results.items()),
        "",
        "| 조건 | 문항당 시간(중간값 · 95%) | 문항당 호출 | 문항당 토큰(입력 · 출력) |",
        "|---|---|---|---|",
    ]
    for label, trials in results.items():
        n, times = len(trials), [t.seconds for t in trials]
        lines.append(
            f"| {label} | {percentile(times, 0.5):.1f}초 · {percentile(times, 0.95):.1f}초 | "
            f"{sum(t.meter.calls for t in trials) / n:.1f}번 | "
            f"{sum(t.meter.input_tokens for t in trials) / n:,.0f} · "
            f"{sum(t.meter.output_tokens for t in trials) / n:,.0f} |"
        )
    for label, trials in results.items():
        lines += ["", f"## 틀린 문항 · {label}", ""]
        failed = [t for t in trials if t.wrong]
        for case_id in dict.fromkeys(t.case.id for t in failed):
            mine = [t for t in failed if t.case.id == case_id]
            why = " / ".join(dict.fromkeys(w for t in mine for w in t.wrong))
            lines.append(f"- {case_id} ({len(mine)}/{repeat}번 틀림) {mine[0].case.text} → {why}")
        if not failed:
            lines.append("- 없음")
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--golden", default="evals/golden_v1.json")
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--out", default="")
    parser.add_argument("--show", action="store_true", help="문항마다 부른 도구와 답을 보여 준다")
    parser.add_argument("--only", default="", help="이 글자가 든 조건만 (예: '켬 · OpenAI')")
    args = parser.parse_args()
    key, model = os.environ["OPENAI_API_KEY"], os.environ.get("HTK_OPENAI_MODEL", DEFAULT_MODEL)
    cases = [c for c in load(Path(args.golden)) for _ in range(args.repeat)]
    real = MemoryPolicyIndex(CLAUSES, OpenAIEmbedder(httpx.Client(timeout=30.0), key))
    conditions: list[tuple[str, bool, PolicyIndex | None]] = [
        ("하네스 켬 · 연습용 임베딩", True, None),
        ("하네스 켬 · OpenAI 임베딩", True, real),
        ("하네스 끔 · 연습용 임베딩", False, None),
    ]
    results = {}
    with ThreadPoolExecutor(args.workers) as pool:
        for label, on, index in conditions:
            if args.only not in label:
                continue
            jobs = [pool.submit(attempt, case, on, key, model, index) for case in cases]
            results[label] = [job.result() for job in jobs]
    if args.show:
        for label, trials in results.items():
            for t in trials:
                steps = " → ".join(f"{r.tool}:{r.decision}" for r in t.out.records)
                print(f"[{label}] {t.case.id} {t.wrong or '통과'} | {steps} | {t.out.reply}")
    text = write_up(model, args.repeat, results)
    print(text)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
