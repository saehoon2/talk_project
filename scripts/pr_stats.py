"""PR이 얼마나 크고 얼마나 퍼졌는지 표로 보여 준다. 리뷰하는 사람이 어디부터 볼지 고르게 돕는다.

실행: uv run python scripts/pr_stats.py origin/main
"""

import subprocess
import sys
from collections import Counter
from dataclasses import dataclass

SLICES = "agent_server/agent_server/slices/"
CORE = "agent_server/agent_server/core/"
REVIEW_LINES = 400  # 이보다 크면 나눠서 올리기를 권한다
GENERATED = ("uv.lock", "docs/policies/", "docs/media/")  # 사람이 쓰지 않은 파일


@dataclass(frozen=True)
class Change:
    path: str
    added: int
    removed: int


def parse(numstat: str) -> list[Change]:
    """git diff --numstat의 출력. 그림·PDF처럼 줄이 없는 파일은 '-'로 나온다."""
    found = []
    for line in filter(None, numstat.splitlines()):
        added, removed, path = line.split("\t", 2)
        found.append(Change(path, int(added.replace("-", "0")), int(removed.replace("-", "0"))))
    return found


def area(path: str) -> str:
    """이 파일이 속한 곳. 슬라이스는 업무마다 따로 센다."""
    if path.startswith(SLICES):
        return "slices/" + path.removeprefix(SLICES).split("/")[0]
    if path.startswith(CORE):
        return "하네스 코어"
    return path.split("/")[0] if "/" in path else "(맨 위 파일)"


def summary(changes: list[Change]) -> str:
    written = [c for c in changes if not c.path.startswith(GENERATED)]
    code = [c for c in written if not c.path.startswith(("tests/", "docs/", "README"))]
    lines = sum(c.added + c.removed for c in written)
    areas = Counter(area(c.path) for c in code)
    slices = [a for a in areas if a.startswith("slices/")]
    size = "한 번에 보기 좋음" if lines <= REVIEW_LINES else "큼. 나눌 수 있는지 보기"
    rows = [
        ("바뀐 줄 (자동으로 만든 파일 제외)", f"{lines}줄 · {size}"),
        ("동작하는 코드 파일", f"{len(code)}개"),
        ("시험 파일", f"{sum(c.path.startswith('tests/') for c in written)}개"),
        ("하네스 코어", "바뀜: 꼼꼼히 보기" if areas["하네스 코어"] else "그대로"),
        ("메시지 서버", "바뀜" if areas["message_server"] else "그대로"),
        ("업무 슬라이스", ", ".join(slices) or "그대로"),
    ]
    table = ["### 이 PR의 크기와 범위", "", "| 항목 | 값 |", "|---|---|"]
    table += [f"| {name} | {value} |" for name, value in rows]
    table += ["", "| 어디 | 코드 파일 |", "|---|---|"]
    return "\n".join([*table, *(f"| {name} | {n} |" for name, n in areas.most_common())]) + "\n"


def main() -> None:
    base = sys.argv[1] if len(sys.argv) > 1 else "origin/main"
    command = ["git", "-c", "core.quotepath=off", "diff", "--numstat", "--no-renames"]
    done = subprocess.run([*command, f"{base}...HEAD"], capture_output=True, text=True, check=True)
    print(summary(parse(done.stdout)))


if __name__ == "__main__":
    main()
