"""규정 조항을 PostgreSQL(policy_chunks)에 넣는다. 규정이 바뀌면 다시 실행한다.

실행: HTK_AGENT_DSN=... uv run python scripts/index_policies.py
      (HTK_EMBEDDER=openai면 OpenAI 임베딩, 기본은 연습용 hash-256)
"""

import os

from agent_server.main import build_embedder
from agent_server.slices.policy_qa.clauses import CLAUSES
from agent_server.slices.policy_qa.pg_index import PostgresPolicyIndex


def main() -> None:
    index = PostgresPolicyIndex(os.environ["HTK_AGENT_DSN"], build_embedder())
    print(f"넣은 조항: {index.rebuild(CLAUSES)}개")


if __name__ == "__main__":
    main()
