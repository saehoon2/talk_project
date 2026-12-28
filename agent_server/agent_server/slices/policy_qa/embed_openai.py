"""진짜 의미 임베딩: OpenAI Embeddings API를 HTTP로 부른다. 키가 있어야 한다(직접 실행)."""

import httpx

from agent_server.slices.policy_qa.search import normalize

API_URL = "https://api.openai.com/v1/embeddings"


class EmbeddingError(Exception):
    """임베딩을 받아 오지 못함."""


class OpenAIEmbedder:
    keyword_weight = 0.2
    min_score = 0.2  # 후보를 넉넉히 넘기고, 관계있는 조항인지는 LLM이 읽고 가린다

    def __init__(self, http: httpx.Client, api_key: str, model: str = "text-embedding-3-large"):
        self._http = http
        self._api_key = api_key
        self.name = f"openai:{model}"
        self._model = model

    def embed(self, texts: list[str]) -> list[list[float]]:
        headers = {"Authorization": f"Bearer {self._api_key}"}
        try:
            resp = self._http.post(
                API_URL, json={"model": self._model, "input": texts}, headers=headers
            )
        except httpx.TransportError as exc:
            raise EmbeddingError("OpenAI에 연결할 수 없습니다") from exc
        if resp.is_error:
            raise EmbeddingError(f"OpenAI 오류 ({resp.status_code})")
        items = sorted(resp.json()["data"], key=lambda d: d["index"])  # 보낸 순서대로
        return [normalize(item["embedding"]) for item in items]
