"""PR 크기 요약 시험."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from pr_stats import area, parse, summary

SLICE = "agent_server/agent_server/slices/expense/tools.py"


def test_슬라이스와_코어를_나눠_센다() -> None:
    assert area(SLICE) == "slices/expense"
    assert area("agent_server/agent_server/core/audit.py") == "하네스 코어"
    assert area("README.md") == "(맨 위 파일)"


def test_크기와_범위를_알려_주고_자동으로_만든_파일은_빼고_센다() -> None:
    small = summary(parse(f"10\t2\t{SLICE}\n5\t0\ttests/test_x.py\n-\t-\tdocs/policies/a.pdf\n"))
    assert "17줄 · 한 번에 보기 좋음" in small and "| 하네스 코어 | 그대로 |" in small
    assert "| 업무 슬라이스 | slices/expense |" in small
    big = summary(parse("500\t0\tagent_server/agent_server/core/audit.py\n900\t0\tuv.lock\n"))
    assert "500줄 · 큼" in big and "바뀜: 꼼꼼히 보기" in big
