import httpx
import pytest
from agent_server.slices.policy_qa.clauses import CLAUSES
from agent_server.slices.policy_qa.embed_openai import EmbeddingError, OpenAIEmbedder
from agent_server.slices.policy_qa.search import (
    HashEmbedder,
    MemoryPolicyIndex,
    cosine,
    keyword_score,
    trigrams,
)


def test_글자_조각은_단어마다_앞뒤를_채워_자른다() -> None:
    assert trigrams("숙박비") == {"  숙", " 숙박", "숙박비", "박비 "}


def test_조사가_붙어도_키워드_점수가_남는다() -> None:
    assert keyword_score("숙박비", "숙박비 한도") == 1.0
    assert keyword_score("숙박비", "숙박비는 1박에") == 0.75  # 조사 때문에 끝 조각 하나가 다름
    assert keyword_score("주차장", "숙박비는 1박에") == 0.0


def test_조항은_인용할_이름을_가진다() -> None:
    assert {"출장규정 제7조 2항", "경비규정 제20조"} <= {c.cite for c in CLAUSES}
    assert len({c.cite for c in CLAUSES}) == len(CLAUSES)  # 같은 조항이 두 번 있지 않다


def test_임베딩은_길이가_1인_벡터이고_같은_글은_유사도_1() -> None:
    [a, b] = HashEmbedder().embed(["출장 숙박비 한도", "출장 숙박비 한도"])
    assert len(a) == 256
    assert cosine(a, b) == pytest.approx(1.0)


def test_하이브리드_검색은_근거_조항을_맨_앞에() -> None:
    index = MemoryPolicyIndex(CLAUSES, HashEmbedder())
    hits = index.search("심야 택시비 규정 알려 줘")
    assert hits[0].clause.cite == "경비규정 제18조 2항"
    assert hits[0].score == pytest.approx(0.5 * hits[0].keyword + 0.5 * hits[0].semantic, abs=1e-3)


def test_관련_조항이_없으면_빈_목록() -> None:
    assert MemoryPolicyIndex(CLAUSES, HashEmbedder()).search("주차장 이용 규정 알려 줘") == []


def test_OpenAI_임베딩은_보낸_순서대로_받는다() -> None:
    def fake(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer sk-test"
        data = [{"index": 1, "embedding": [0.0, 2.0]}, {"index": 0, "embedding": [3.0, 4.0]}]
        return httpx.Response(200, json={"data": data})

    embedder = OpenAIEmbedder(httpx.Client(transport=httpx.MockTransport(fake)), "sk-test")
    assert embedder.embed(["가", "나"]) == [[0.6, 0.8], [0.0, 1.0]]  # 길이 1로 맞춤
    assert embedder.name == "openai:text-embedding-3-large"


def test_OpenAI_오류는_EmbeddingError() -> None:
    http = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(429)))
    with pytest.raises(EmbeddingError, match="429"):
        OpenAIEmbedder(http, "sk-test").embed(["가"])
