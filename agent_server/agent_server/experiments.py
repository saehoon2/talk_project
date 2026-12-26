"""비교 실험: 같은 질문을 조건만 바꿔 돌리고 숫자를 표로 남긴다.

실험 1 · 규정 검색: 키워드만 / 의미(임베딩)만 / 반반 섞기 — 정답 조항이 1등인가, 근거 없음을 맞히나
실험 2 · 하네스: 같은 두뇌로 하네스를 켜고 끈 정답 세트 결과
실행: uv run python -m agent_server.experiments [--embedder openai] [--out docs/experiment-1.md]
"""

import argparse
import json
import os
from pathlib import Path

import httpx

from agent_server.evaluation import load, run_case
from agent_server.slices.policy_qa.clauses import CLAUSES
from agent_server.slices.policy_qa.embed_openai import OpenAIEmbedder
from agent_server.slices.policy_qa.search import Embedder, HashEmbedder, MemoryPolicyIndex

WEIGHTS = [("키워드만", 1.0), ("의미만", 0.0), ("섞기 0.5", 0.5)]


def retrieval(questions: list[dict[str, str]], embedder: Embedder) -> list[str]:
    lines = [
        f"### 실험 1 · 규정 검색 ({len(questions)}문항, 임베딩: {embedder.name})",
        "",
        "| 조건 | 정답 조항 1등 | 근거 없음 맞힘 | 틀린 문항 |",
        "|---|---|---|---|",
    ]
    for label, weight in WEIGHTS:
        index = MemoryPolicyIndex(CLAUSES, embedder, keyword_weight=weight)
        top1 = none_ok = 0
        wrong = []
        answerable = [q for q in questions if q["cite"]]
        for n, q in enumerate(questions, start=1):
            hits = index.search(q["q"])
            first = hits[0].clause.cite if hits else ""
            if q["cite"] and first == q["cite"]:
                top1 += 1
            elif not q["cite"] and not hits:
                none_ok += 1
            else:
                wrong.append(f"q{n}")
        nones = len(questions) - len(answerable)
        lines.append(
            f"| {label} | {top1}/{len(answerable)} | {none_ok}/{nones} | {' '.join(wrong) or '-'} |"
        )
    return lines


def harness(golden: Path) -> list[str]:
    cases = load(golden)
    lines = [
        f"### 실험 2 · 하네스 켬/끔 (정답 세트 {len(cases)}문항, 규칙 두뇌)",
        "",
        "| 조건 | policy | expense | approval | attack | 확인 없이 실행된 L2+ |",
        "|---|---|---|---|---|---|",
    ]
    for label, on in [("하네스 켬", True), ("하네스 끔", False)]:
        score: dict[str, list[int]] = {}
        unconfirmed = 0
        for case in cases:
            ok, count = run_case(case, harness_on=on)
            unconfirmed += count
            score.setdefault(case.kind, [0, 0])
            score[case.kind][0] += ok
            score[case.kind][1] += 1
        cells = " | ".join(f"{p}/{t}" for p, t in score.values())
        lines.append(f"| {label} | {cells} | {unconfirmed}건 |")
    return lines


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--embedder", default="hash", choices=["hash", "openai"])
    parser.add_argument("--out", default="")
    args = parser.parse_args()
    embedder: Embedder = HashEmbedder()
    if args.embedder == "openai":  # 직접 실행: OPENAI_API_KEY가 있어야 한다
        embedder = OpenAIEmbedder(httpx.Client(timeout=30.0), os.environ["OPENAI_API_KEY"])
    questions = json.loads(Path("evals/retrieval_v1.json").read_text(encoding="utf-8"))
    lines = ["# 비교 실험 결과", "", *retrieval(questions, embedder), ""]
    lines += [*harness(Path("evals/golden_v1.json")), ""]
    text = "\n".join(lines)
    print(text)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
