"""하이브리드 검색 점수 보기: 질문마다 상위 3개 조항의 키워드·의미·합친 점수를 찍는다.

실행: uv run python playground/search_demo.py
"""

from agent_server.slices.policy_qa.clauses import CLAUSES
from agent_server.slices.policy_qa.search import HashEmbedder, MemoryPolicyIndex

QUESTIONS = ["출장 숙박비 한도가 얼마야?", "심야 택시비 규정 알려 줘", "주차장 이용 규정 알려 줘"]

index = MemoryPolicyIndex(CLAUSES, HashEmbedder())
for question in QUESTIONS:
    print(f"질문: {question}")
    hits = index.search(question)
    for h in hits:
        print(f"  {h.score:.3f} = 키워드 {h.keyword:.3f} · 의미 {h.semantic:.3f}  {h.clause.cite}")
    if not hits:
        print(f"  (기준 {HashEmbedder.min_score} 이상인 조항 없음 → 근거 없음)")
