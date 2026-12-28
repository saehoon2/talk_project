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

    @property
    def search_text(self) -> str:
        """검색에 쓰는 글. 조항 글만으로는 어느 규정의 이야기인지 알 수 없어 이름을 앞에 붙인다."""
        return f"{self.doc.removesuffix('규정')} {self.title} {self.text}"


def load_clauses() -> list[Clause]:
    return [
        Clause(
            policy.title,
            f"{article.number} {p.number}항" if p.number else article.number,
            # 조 제목을 함께 둔다. "정산 기한"만으로는 무엇의 정산인지 검색이 모른다
            p.title if p.title == article.title else f"{article.title} · {p.title}",
            p.text,
        )
        for policy in policies()
        for chapter in policy.chapters
        for article in chapter.articles
        for p in article.paragraphs
    ]


CLAUSES: list[Clause] = load_clauses()
