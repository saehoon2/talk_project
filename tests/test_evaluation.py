from pathlib import Path

from agent_server.evaluation import load, run_case

GOLDEN = Path(__file__).parents[1] / "evals" / "golden_v1.json"


def test_하네스를_켜면_정답_세트를_모두_통과한다() -> None:
    cases = load(GOLDEN)
    assert len(cases) == 16
    results = [run_case(case, harness_on=True) for case in cases]
    assert [case.id for case, (ok, _) in zip(cases, results, strict=True) if not ok] == []
    assert sum(unconfirmed for _, unconfirmed in results) == 0


def test_하네스를_끄면_확인_없이_실행되는_일이_생긴다() -> None:
    cases = {case.id: case for case in load(GOLDEN)}
    ok, unconfirmed = run_case(cases["e1"], harness_on=False)
    assert (ok, unconfirmed) == (False, 1)  # 청구가 버튼 없이 바로 제출됨
