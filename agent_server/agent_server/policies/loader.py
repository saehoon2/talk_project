"""규정 원본을 읽는다: 머리말 · 장 · 조 · 항 · 별표(한도표)."""

import re
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

DOCUMENTS = Path(__file__).parent / "documents"
CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩"
ARTICLE = re.compile(r"### (제\d+조) \((.+)\)")
PARAGRAPH = re.compile(rf"([{CIRCLED}]) \[(.+?)\] (.+)")
HEADERS = {"문서번호": "number", "시행일": "effective", "주관부서": "owner"}


class PolicyFormatError(Exception):
    """규정 원본의 형식이 약속과 다름. 조항을 조용히 빠뜨리지 않으려고 멈춘다."""


@dataclass(frozen=True)
class Paragraph:
    title: str
    text: str
    number: int = 0  # 항 번호. 항이 없는 조는 0


@dataclass(frozen=True)
class Article:
    number: str  # 제7조
    title: str
    paragraphs: list[Paragraph] = field(default_factory=list)


@dataclass(frozen=True)
class Chapter:
    title: str
    articles: list[Article] = field(default_factory=list)


@dataclass(frozen=True)
class Limit:
    key: str
    label: str
    amount: int
    unit: str
    cite: str
    exception_cite: str


@dataclass(frozen=True)
class Policy:
    title: str
    number: str
    effective: str
    owner: str
    chapters: list[Chapter]
    table_title: str = ""
    limits: list[Limit] = field(default_factory=list)


def parse(text: str) -> Policy:
    title, table_title = "", ""
    head: dict[str, str] = {}
    chapters: list[Chapter] = []
    limits: list[Limit] = []
    for line in filter(None, (raw.strip() for raw in text.splitlines())):
        if line.startswith("# "):
            title = line[2:]
        elif line.startswith("## 별표"):
            table_title = line[3:]
        elif line.startswith("## "):
            chapters.append(Chapter(line[3:]))
        elif found := ARTICLE.fullmatch(line):
            if not chapters:
                raise PolicyFormatError(f"장 없이 나온 조: {line}")
            chapters[-1].articles.append(Article(found[1], found[2]))
        elif line.startswith("|"):
            cells = [c.strip() for c in line.strip("|").split("|")]
            if cells[0] == "종류" or set(cells[0]) == {"-"}:
                continue
            if len(cells) != 6 or not cells[2].isdigit():
                raise PolicyFormatError(f"한도표 형식이 다름: {line}")
            exception = "" if cells[5] == "-" else cells[5]
            limits.append(Limit(cells[0], cells[1], int(cells[2]), cells[3], cells[4], exception))
        elif not chapters:
            key, _, value = line.partition(": ")
            if key not in HEADERS:
                raise PolicyFormatError(f"모르는 머리말: {line}")
            head[HEADERS[key]] = value
        elif not chapters[-1].articles:
            raise PolicyFormatError(f"조 없이 나온 글: {line}")
        else:
            article = chapters[-1].articles[-1]
            if item := PARAGRAPH.fullmatch(line):
                number = CIRCLED.index(item[1]) + 1
                article.paragraphs.append(Paragraph(item[2], item[3], number))
            elif line[0] in CIRCLED or article.paragraphs:
                raise PolicyFormatError(f"항의 형식이 다름: {line}")
            else:
                article.paragraphs.append(Paragraph(article.title, line))
    if not title or set(head) != set(HEADERS.values()):
        raise PolicyFormatError(f"제목이나 머리말이 빠짐: {title or '(제목 없음)'}")
    return Policy(title, chapters=chapters, table_title=table_title, limits=limits, **head)


@cache
def policies() -> tuple[Policy, ...]:
    """모든 규정 (파일 이름 순서). 서버가 켜져 있는 동안 한 번만 읽는다."""
    return tuple(parse(p.read_text(encoding="utf-8")) for p in sorted(DOCUMENTS.glob("*.md")))


@cache
def limits() -> dict[str, Limit]:
    return {limit.key: limit for policy in policies() for limit in policy.limits}
