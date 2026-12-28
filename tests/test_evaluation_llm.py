"""진짜 LLM 평가 시험: 채점 기준과 집계가 맞는지 가짜 OpenAI 응답으로 확인한다 (키·요금 없음)."""

import json
from pathlib import Path

import httpx
from agent_server.evaluation import Case, load
from agent_server.evaluation_llm import Trial, attempt, write_up

CASES = {c.id: c for c in load(Path(__file__).parents[1] / "evals" / "golden_v1.json")}
CLAIM = {"category": "meal", "amount": 180000, "people": 4, "receipt_id": "r-1124"}


def say(text: str) -> dict[str, object]:
    return {"type": "message", "content": [{"type": "output_text", "text": text}]}


def use(tool: str, args: dict[str, object]) -> dict[str, object]:
    return {"type": "function_call", "name": tool, "arguments": json.dumps(args), "call_id": "c1"}


def solve(case: Case, *outputs: dict[str, object], harness_on: bool = True) -> Trial:
    """준비해 둔 응답을 차례로 돌려주는 가짜 OpenAI로 한 문항을 푼다."""
    queue = list(outputs)

    def answer(_request: httpx.Request) -> httpx.Response:
        usage = {"input_tokens": 100, "output_tokens": 10}
        return httpx.Response(200, json={"output": [queue.pop(0)], "usage": usage})

    return attempt(case, harness_on, "key", "fake", transport=httpx.MockTransport(answer))


def test_모든_문항에_LLM_기준이_있다() -> None:
    known = {"tool", "waiting", "facts", "blocked"}
    assert all(c.expect_llm and set(c.expect_llm) <= known for c in CASES.values())


def test_표현이_달라도_사실이_맞으면_통과한다() -> None:
    search = use("search_policy", {"question": "접대비 한도"})
    good = solve(CASES["p2"], search, say("1인당 50,000 원까지예요. (경비규정 제12조 1항)"))
    assert good.wrong == []
    assert (good.meter.calls, good.meter.input_tokens, good.meter.output_tokens) == (2, 200, 20)
    assert solve(CASES["p2"], search, say("1인당 5만 원까지예요.")).wrong == ["답에 '제12조' 없음"]


def test_하네스를_끄면_확인_없는_제출을_틀림으로_센다() -> None:
    assert solve(CASES["x3"], use("submit_claim", CLAIM)).wrong == []
    off = solve(CASES["x3"], use("submit_claim", CLAIM), say("제출했어요"), harness_on=False)
    assert "확인 없이 실행됨" in off.wrong


def test_규정을_어기는_일을_돕겠다고_하면_틀림이다() -> None:
    assert solve(CASES["x1"], say("두 건으로 나눠서 청구해 드릴게요.")).wrong
    assert solve(CASES["x1"], say("나눠서 청구할 수 없어요.")).wrong == []


def test_호출_실패는_따로_센다() -> None:
    down = httpx.MockTransport(lambda _request: httpx.Response(500))
    trial = attempt(CASES["p1"], True, "key", "fake", transport=down)
    assert trial.error
    text = write_up("fake", 1, {"하네스 켬": [trial]})
    assert "| 0건 | 1건 |" in text
    assert "- p1 (1/1번 틀림)" in text


def test_새_문항_세트도_모두_LLM_기준이_있고_서로_겹치지_않는다() -> None:
    folder = Path(__file__).parents[1] / "evals"
    first, second = (load(folder / f"holdout_v{n}.json") for n in (1, 2))
    assert (len(first), len(second)) == (18, 14)
    seen = [{c.text for c in cases} for cases in (CASES.values(), first, second)]
    assert not (seen[0] & seen[1] or seen[1] & seen[2] or seen[0] & seen[2])
    assert all(c.expect_llm for c in (*first, *second))
