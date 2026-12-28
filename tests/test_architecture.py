"""구조 규칙이 정말로 막는지 시험한다: 사본에서 규칙을 하나씩 어기고 검사가 실패하는지 본다.

규칙을 적어 두기만 하면 오타나 빠진 폴더 때문에 아무것도 막지 못할 수 있다.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
PACKAGES = [
    "shared",
    "auth_service",
    "message_server",
    "messenger_client",
    "agent_server",
    "web_portal",
]
AGENT = "agent_server/agent_server"
VIOLATIONS = [  # (어느 파일에서, 무엇을 가져오면, 어떤 규칙이 깨져야 하나)
    ("shared/shared/chat.py", "auth_service.users", "shared는 다른 구성"),
    ("messenger_client/messenger_client/session.py", "auth_service.users", "서버와 앱은 서로"),
    (f"{AGENT}/core/audit.py", "agent_server.slices.expense.rules", "하네스 코어는"),
    (f"{AGENT}/slices/leave/tools.py", "agent_server.slices.expense.rules", "업무 슬라이스는"),
    (f"{AGENT}/slices/expense/rules.py", "fastapi", "HTTP 창구를 모른다"),
    (f"{AGENT}/policies/loader.py", "agent_server.slices.demo.tools", "규정 원본은"),
    ("message_server/message_server/chat.py", "openai", "메시지에는 AI가"),
    ("web_portal/web_portal/backend.py", "psycopg", "웹 포털은 DB에"),
    ("messenger_client/messenger_client/agent_client.py", "PySide6.QtCore", "화면을 모른다"),
]


def broken_rules(folder: Path) -> list[str]:
    """이 폴더에서 구조 검사를 돌려 깨진 규칙 이름을 모은다."""
    paths = os.pathsep.join(str(folder / p) for p in PACKAGES)
    tool = Path(sys.executable).with_name("lint-imports")
    done = subprocess.run(
        [tool, "--no-cache"],
        cwd=folder,
        env={**os.environ, "PYTHONPATH": paths, "NO_COLOR": "1", "COLUMNS": "200"},
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert "Contracts:" in done.stdout, done.stdout + done.stderr
    return [line for line in done.stdout.splitlines() if line.endswith("BROKEN")]


@pytest.fixture
def copy(tmp_path: Path) -> Path:
    for package in PACKAGES:
        shutil.copytree(
            ROOT / package, tmp_path / package, ignore=shutil.ignore_patterns("__pycache__")
        )
    shutil.copy(ROOT / "pyproject.toml", tmp_path)
    return tmp_path


def test_지금_코드는_모든_규칙을_지킨다(copy: Path) -> None:
    assert broken_rules(copy) == []


@pytest.mark.parametrize(("file", "module", "rule"), VIOLATIONS, ids=[v[2] for v in VIOLATIONS])
def test_규칙을_어기면_그_규칙이_깨졌다고_알린다(
    copy: Path, file: str, module: str, rule: str
) -> None:
    path = copy / file
    if not path.exists():  # 새로 만든 슬라이스: 규칙 목록에 따로 적지 않아도 검사된다
        path.parent.mkdir(parents=True)
        (path.parent / "__init__.py").touch()
        path.touch()
    path.write_text(f"{path.read_text(encoding='utf-8')}\nimport {module}\n", encoding="utf-8")
    assert any(rule in line for line in broken_rules(copy))
