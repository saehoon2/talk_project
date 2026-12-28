"""검색에 쓰는 조항 목록. 규정 원본(policies/documents)에서 항 하나를 조항 하나로 꺼낸다."""

from dataclasses import dataclass

from agent_server.policies.loader import policies


@dataclass(frozen=True)
class Clause:
    doc: str  # 규정 이름 (예: 출장규정)
    article: str  # 조항 (예: 제7조 2항)
    title: str
    text: str

    @property
    def cite(self) -> str:
        return f"{self.doc} {self.article}"


def load_clauses() -> list[Clause]:
    return [
        Clause(
            policy.title,
            f"{article.number} {p.number}항" if p.number else article.number,
            p.title,
            p.text,
        )
        for policy in policies()
        for chapter in policy.chapters
        for article in chapter.articles
        for p in article.paragraphs
    ]


CLAUSES: list[Clause] = load_clauses()
