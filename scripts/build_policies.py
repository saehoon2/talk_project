"""규정 원본(agent_server/policies/documents)으로 PDF를 만든다. 규정을 고치면 다시 실행한다.

실행: uv run python scripts/build_policies.py  → docs/policies/*.pdf
"""

from pathlib import Path

from agent_server.policies.loader import policies
from agent_server.policies.pdf import render_policy

OUT = Path("docs/policies")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for policy in policies():
        path = OUT / f"{policy.title}.pdf"
        path.write_bytes(render_policy(policy))
        print(f"만들었습니다: {path}")


if __name__ == "__main__":
    main()
