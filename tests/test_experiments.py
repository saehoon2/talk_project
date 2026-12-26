"""비교 실험 시험: 표가 만들어지고, 연습용 임베딩에서 나온 결과가 그대로인지."""

import json
from pathlib import Path

from agent_server.experiments import harness, retrieval
from agent_server.slices.policy_qa.search import HashEmbedder

QUESTIONS = json.loads(Path("evals/retrieval_v1.json").read_text(encoding="utf-8"))


def top1(line: str) -> int:
    return int(line.split("|")[2].split("/")[0])


def test_검색_실험_표() -> None:
    lines = retrieval(QUESTIONS, HashEmbedder())
    rows = {
        line.split("|")[1].strip(): line for line in lines if line.startswith("| ") and "/" in line
    }
    assert set(rows) == {"키워드만", "의미만", "섞기 0.5"}
    # 연습용 임베딩(글자 모양만 봄)으로는 의미 점수가 도움이 안 된다 — 이것이 실험이 보여 주는 사실
    assert top1(rows["키워드만"]) > top1(rows["의미만"])
    assert all(
        line.split("|")[3].strip() == "2/2" for line in rows.values()
    )  # 근거 없음은 모두 맞힘


def test_하네스_실험_표() -> None:
    lines = harness(Path("evals/golden_v1.json"))
    assert lines[-2].endswith("| 0건 |")  # 하네스 켬
    assert lines[-1].endswith("| 4건 |")  # 하네스 끔
