"""경비 항목. 항목 하나에 대해 알아야 할 것이 모두 여기 한 곳에 있다.

금액과 근거 조항은 규정 원본의 한도표에 있고, 여기에는 이름·부르는 말·세는 방법·고를 한도를 적는다.
새 항목: ① 규정 원본의 한도표에 한 줄 ② 아래 CATEGORIES에 하나. 둘이 어긋나면 서버가 켜지지 않는다.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal

from agent_server.policies.loader import PolicyFormatError, limits

METRO = ("서울", "부산", "대구", "인천", "광주", "대전", "울산")  # 서울·광역시
Counts = Literal["people", "nights", "once"]


@dataclass(frozen=True)
class Spend:
    """한도를 고르는 데 필요한 사정."""

    city: str = ""
    late_night: bool = False


@dataclass(frozen=True)
class Category:
    key: str  # DB에 저장하는 값
    name: str  # 결재 문서에 쓰는 이름
    title: str  # 목록에서 부르는 이름
    words: tuple[str, ...]  # 사용자가 이 항목을 부르는 말
    counts: Counts  # 한도에 무엇을 곱하나: 사람 수 · 박 수 · 곱하지 않음
    limit_keys: tuple[str, ...]  # 한도표에서 쓰는 줄
    choose: Callable[[Spend], str]  # 사정에 따라 그중 어느 줄인가
    notes: dict[str, str] = field(default_factory=dict)  # 한도 설명 뒤에 붙일 말


_ALL = [
    Category(
        "meal",
        "접대비(식대)",
        "거래처 식대",
        ("점심", "저녁", "식대", "식사"),
        "people",
        ("meal",),
        lambda _spend: "meal",
    ),
    Category(
        "taxi",
        "교통비(택시)",
        "업무 택시",
        ("택시",),
        "once",
        ("taxi", "taxi_night"),
        lambda spend: "taxi_night" if spend.late_night else "taxi",
        {"taxi_night": " (23시 이후)"},
    ),
    Category(
        "lodging",
        "숙박비",
        "출장 숙박",
        ("숙박", "호텔"),
        "nights",
        ("lodging_metro", "lodging_other"),
        lambda spend: "lodging_metro" if spend.city in METRO else "lodging_other",
    ),
    Category(
        "book",
        "도서비",
        "업무용 도서",
        ("도서", "책값", "서적"),
        "once",
        ("book",),
        lambda _spend: "book",
    ),
]


def check(categories: list[Category], known_limits: set[str]) -> dict[str, Category]:
    """항목과 한도표가 빠짐없이 짝이 맞는지 본다. 어긋난 채로 엉뚱한 한도를 쓰지 않으려고 멈춘다."""
    used = [key for c in categories for key in c.limit_keys]
    if missing := set(used) - known_limits:
        raise PolicyFormatError(f"규정 한도표에 없는 한도: {', '.join(sorted(missing))}")
    if unused := known_limits - set(used):
        raise PolicyFormatError(f"어느 항목도 쓰지 않는 한도: {', '.join(sorted(unused))}")
    if len(set(used)) != len(used) or len({c.key for c in categories}) != len(categories):
        raise PolicyFormatError("항목이나 한도가 겹침")
    return {c.key: c for c in categories}


CATEGORIES: dict[str, Category] = check(_ALL, set(limits()))


def category_name(key: str) -> str:
    """항목이 없어졌더라도 옛 청구를 볼 수 있게, 모르는 값은 그대로 돌려준다."""
    return CATEGORIES[key].name if key in CATEGORIES else key


def known(key: str) -> str:
    if key not in CATEGORIES:
        raise ValueError(f"모르는 경비 항목: {key}")
    return key
