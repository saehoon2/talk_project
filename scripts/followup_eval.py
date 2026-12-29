"""이어지는 대화 평가: 앞에서 다른 규정을 묻고 답한 뒤에도, 규정을 다시 찾아보고 맞게 답하는가.

한 사람과의 대화 하나에서 질문을 차례로 던진다. OPENAI_API_KEY가 필요하고 요금이 든다.
실행: uv run python scripts/followup_eval.py --repeat 20
"""

import argparse
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
from agent_server.core.agent.loop import UNAVAILABLE, Agent, describe
from agent_server.core.agent.memory import MemoryConversations
from agent_server.core.agent.pending import MemoryPendingStore
from agent_server.core.audit import MemoryAuditLog
from agent_server.core.harness.context import CallContext
from agent_server.core.harness.runner import Harness
from agent_server.core.llm.openai_llm import DEFAULT_MODEL, OpenAILLM
from agent_server.core.notify import MemoryNotifier
from agent_server.main import build_registry
from agent_server.slices.approval.org import SAMPLE_ORG
from agent_server.slices.approval.store import MemoryClaimStore
from agent_server.slices.expense.receipt import SampleReceiptReader
from agent_server.slices.policy_qa.clauses import CLAUSES
from agent_server.slices.policy_qa.embed_openai import OpenAIEmbedder
from agent_server.slices.policy_qa.grounding import PolicyGrounding, amounts
from agent_server.slices.policy_qa.search import MemoryPolicyIndex


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--file", default="evals/followup_v1.json")
    parser.add_argument("--repeat", type=int, default=20)
    parser.add_argument("--no-check", action="store_true", help="근거 확인을 끄고 비교한다")
    args = parser.parse_args()
    talk = json.loads(Path(args.file).read_text(encoding="utf-8"))
    key, model = os.environ["OPENAI_API_KEY"], os.environ.get("HTK_OPENAI_MODEL", DEFAULT_MODEL)
    index = MemoryPolicyIndex(CLAUSES, OpenAIEmbedder(httpx.Client(timeout=30.0), key))
    # 실제 서버와 같은 도구를 모두 넣는다. 도구가 하나뿐이면 문제가 쉬워진다
    registry = build_registry(
        MemoryNotifier(), MemoryClaimStore(), index, SampleReceiptReader(), SAMPLE_ORG
    )

    def play(n: int) -> list[tuple[str, bool, str]]:
        with httpx.Client(timeout=60.0) as http:
            agent = Agent(
                OpenAILLM(http, key, model),
                Harness(registry, MemoryAuditLog()),
                describe(registry),
                MemoryPendingStore(),
                memory=MemoryConversations(),
                check=None if args.no_check else PolicyGrounding(),
            )
            kim = CallContext(f"followup-{n}", "kim", "employee", dept="영업팀")
            for question in talk["before"]:
                agent.run(kim, question)
            start = n % len(talk["ask"])  # 질문 순서에 따른 차이를 줄이려고 돌아가며 시작한다
            done = []
            for item in talk["ask"][start:] + talk["ask"][:start]:
                reply = agent.run(kim, item["q"]).reply
                done.append((item["q"], amounts(item["answer"]) <= amounts(reply), reply))
            return done

    with ThreadPoolExecutor(8) as pool:
        results = [r for played in pool.map(play, range(args.repeat)) for r in played]
    failed = sum(reply == UNAVAILABLE for _, _, reply in results)  # 호출 실패는 실력이 아니다
    results = [r for r in results if r[2] != UNAVAILABLE]
    print(f"맞음 {sum(ok for _, ok, _ in results)}/{len(results)} · 호출 실패 {failed}")
    for question, ok, reply in results:
        if not ok:
            print(f"- {question} → {' '.join(reply.split())[:160]}")


if __name__ == "__main__":
    main()
