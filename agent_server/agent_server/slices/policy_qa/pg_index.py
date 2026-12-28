"""PostgreSQL(pgvector)에 조항과 벡터를 저장하는 색인. 의미 점수는 DB가, 키워드 점수는 앱이 계산.

조항이 수십 개라 키워드 점수는 앱에서 계산해도 충분하다. 수만 개로 늘면 pg_trgm 색인으로 옮긴다.
"""

import psycopg
from psycopg.rows import dict_row

from agent_server.slices.policy_qa.clauses import Clause
from agent_server.slices.policy_qa.search import TOP, Embedder, Hit, combine


def as_vector(values: list[float]) -> str:
    """pgvector가 읽는 글자 모양 '[0.1,0.2,…]'으로 바꾼다."""
    return "[" + ",".join(f"{v:.6f}" for v in values) + "]"


class PostgresPolicyIndex:
    def __init__(self, dsn: str, embedder: Embedder) -> None:
        self._dsn = dsn
        self._embedder = embedder

    def sync(self, clauses: list[Clause]) -> int:
        """규정이나 임베딩이 바뀌었을 때만 다시 넣는다. 넣은 개수(같으면 0)를 돌려준다."""
        with psycopg.connect(self._dsn) as conn:
            stored = conn.execute(
                "SELECT doc, article, title, body, embedder FROM policy_chunks ORDER BY id"
            ).fetchall()
        wanted = [(c.doc, c.article, c.title, c.text, self._embedder.name) for c in clauses]
        return 0 if stored == wanted else self.rebuild(clauses)

    def rebuild(self, clauses: list[Clause]) -> int:
        """조항 전체를 다시 넣는다. 넣은 개수를 돌려준다."""
        vectors = self._embedder.embed([c.search_text for c in clauses])
        with psycopg.connect(self._dsn) as conn:  # 한 트랜잭션: 지우기와 넣기가 함께 된다
            conn.execute("DELETE FROM policy_chunks")
            for clause, vector in zip(clauses, vectors, strict=True):
                conn.execute(
                    "INSERT INTO policy_chunks (doc, article, title, body, embedder, embedding)"
                    " VALUES (%s, %s, %s, %s, %s, %s::vector)",
                    (
                        clause.doc,
                        clause.article,
                        clause.title,
                        clause.text,
                        self._embedder.name,
                        as_vector(vector),
                    ),
                )
        return len(clauses)

    def search(self, query: str, limit: int = TOP) -> list[Hit]:
        [q] = self._embedder.embed([query])
        with psycopg.connect(self._dsn, row_factory=dict_row) as conn:
            rows = conn.execute(  # <=> = 코사인 거리(0~2). 1에서 빼면 코사인 유사도
                "SELECT doc, article, title, body, 1 - (embedding <=> %s::vector) AS semantic"
                " FROM policy_chunks WHERE embedder = %s",
                (as_vector(q), self._embedder.name),
            ).fetchall()
        hits = [
            combine(
                Clause(r["doc"], r["article"], r["title"], r["body"]),
                query,
                r["semantic"],
                self._embedder.keyword_weight,
            )
            for r in rows
        ]
        hits.sort(key=lambda h: h.score, reverse=True)
        return [h for h in hits[:limit] if h.score >= self._embedder.min_score]
