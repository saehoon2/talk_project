"""하이브리드 검색: 키워드 점수(글자 3개 조각) + 의미 점수(임베딩 벡터) → 근거 조항 찾기.

질문과 조항 모두 짧아서, 두 점수를 반반 더한 값이 기준(MIN_SCORE)보다 낮으면 '근거 없음'으로 본다.
"""

import re


def trigrams(text: str) -> set[str]:
    """pg_trgm과 같은 방식: 단어마다 앞에 공백 2개·뒤에 1개를 붙여 3글자씩 자른다."""
    grams: set[str] = set()
    for word in re.findall(r"\w+", text.lower()):
        padded = f"  {word} "
        grams.update(padded[i : i + 3] for i in range(len(padded) - 2))
    return grams


def keyword_score(query: str, text: str) -> float:
    """질문의 조각 중 몇 할이 조항에 들어 있나 (0~1). pg_trgm의 word_similarity와 같은 생각."""
    q = trigrams(query)
    return len(q & trigrams(text)) / len(q) if q else 0.0
