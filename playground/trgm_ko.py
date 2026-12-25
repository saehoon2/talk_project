"""한국어 키워드 검색 실험: 글자 3개 조각(pg_trgm 방식)이 조사·띄어쓰기에 얼마나 버티나.

실행: uv run python playground/trgm_ko.py
"""

from agent_server.slices.policy_qa.search import keyword_score, trigrams

print("숙박비 →", sorted(trigrams("숙박비")))
print("숙박비는 →", sorted(trigrams("숙박비는")))
pairs = [
    ("숙박비", "숙박비"),  # 똑같음
    ("숙박비", "숙박비는"),  # 조사가 붙음
    ("숙박비", "숙박 비용"),  # 띄어쓰기·낱말이 다름
    ("택시비", "교통비"),  # 뜻은 비슷하지만 글자가 다름
    ("한도", "한도액"),  # 두 글자 낱말
]
for query, text in pairs:
    print(f"{query!r:>8} vs {text!r:<10} 점수 {keyword_score(query, text):.2f}")
