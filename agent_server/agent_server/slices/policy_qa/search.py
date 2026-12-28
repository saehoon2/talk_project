"""하이브리드 검색: 키워드 점수(글자 3개 조각) + 의미 점수(임베딩 벡터) → 근거 조항 찾기.

두 점수를 섞은 값이 기준보다 낮으면 '근거 없음'으로 본다. 임베딩마다 점수의 크기가 달라서
섞는 비율과 기준은 임베딩이 정한다 (정답 세트로 정한 값).
"""

import math
import re
import zlib
from dataclasses import dataclass
from typing import Protocol

from agent_server.slices.policy_qa.clauses import Clause

TOP = 8  # 한 번에 넘기는 조항 수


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


class Embedder(Protocol):
    name: str  # 어떤 임베딩인지 (저장한 벡터와 같은 것끼리만 비교해야 한다)
    keyword_weight: float  # 1 = 키워드만, 0 = 의미만
    min_score: float  # 이보다 낮으면 근거로 쓰지 않는다

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class HashEmbedder:
    """연습용 임베딩: 글자 2개 조각을 해시해 256칸 벡터에 센다. 키·비용 없이 같은 결과가 나온다.

    진짜 '의미'는 모른다 — 의미 검색은 OpenAIEmbedder로 바꿔 끼워야 한다(embed_openai.py).
    """

    name = "hash-256"
    keyword_weight = 0.5
    min_score = 0.3

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._one(t) for t in texts]

    @staticmethod
    def _one(text: str) -> list[float]:
        vec = [0.0] * 256
        squeezed = re.sub(r"\s+", "", text.lower())
        for i in range(len(squeezed) - 1):
            vec[zlib.crc32(squeezed[i : i + 2].encode()) % 256] += 1.0
        return normalize(vec)


def normalize(vec: list[float]) -> list[float]:
    size = math.sqrt(sum(v * v for v in vec))
    return [v / size for v in vec] if size else vec


def cosine(a: list[float], b: list[float]) -> float:
    """길이가 1인 두 벡터의 코사인 유사도 = 내적. 같은 방향이면 1, 관계없으면 0 근처."""
    return sum(x * y for x, y in zip(a, b, strict=True))


@dataclass(frozen=True)
class Hit:
    clause: Clause
    score: float  # 합친 점수
    keyword: float
    semantic: float


class PolicyIndex(Protocol):
    def search(self, query: str, limit: int = TOP) -> list[Hit]: ...


def combine(clause: Clause, query: str, semantic: float, keyword_weight: float) -> Hit:
    keyword = keyword_score(query, clause.search_text)
    score = keyword_weight * keyword + (1 - keyword_weight) * semantic
    return Hit(clause, round(score, 3), keyword, semantic)


class MemoryPolicyIndex:
    """조항 벡터를 메모리에 들고 있는 색인. 테스트·연습용."""

    def __init__(
        self, clauses: list[Clause], embedder: Embedder, keyword_weight: float | None = None
    ) -> None:
        self._clauses = clauses
        self._embedder = embedder
        # 비교 실험에서만 비율을 직접 정한다
        self._keyword_weight = embedder.keyword_weight if keyword_weight is None else keyword_weight
        self._vectors = embedder.embed([c.search_text for c in clauses])

    def search(self, query: str, limit: int = TOP) -> list[Hit]:
        [q] = self._embedder.embed([query])
        hits = [
            combine(c, query, cosine(q, v), self._keyword_weight)
            for c, v in zip(self._clauses, self._vectors, strict=True)
        ]
        hits.sort(key=lambda h: h.score, reverse=True)
        return [h for h in hits[:limit] if h.score >= self._embedder.min_score]
